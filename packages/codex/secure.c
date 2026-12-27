// SSL and DNS-SD ABI only. No HTTP, credentials, retries or callbacks into Blood.
#include <stdint.h>
#include <stddef.h>
#if defined(__APPLE__) && defined(CODEX_SSL_LIBRARY) && __has_include(<openssl/ssl.h>)
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <openssl/err.h>
#if OPENSSL_VERSION_MAJOR != 3 && OPENSSL_VERSION_MAJOR != 4
#error Expected OpenSSL 3 or 4
#endif
#include <dlfcn.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <poll.h>
#include <pthread.h>
#include <string.h>
#include <unistd.h>

// Never load a library from the project, a user setting or an environment path.
// Late loading keeps signed-out startup and the sandboxed file executable independent.
#if OPENSSL_VERSION_MAJOR >= 4
#define IDENTITY(X) X(SSL_set1_dnsname)
#else
#define IDENTITY(X) X(SSL_set1_host)
#endif
#define API(X) \
    X(OpenSSL_version_num) X(OPENSSL_init_ssl) X(TLS_client_method) \
    X(SSL_CTX_new) X(SSL_CTX_free) X(SSL_CTX_ctrl) X(SSL_CTX_set_verify) \
    X(SSL_CTX_load_verify_locations) X(SSL_new) X(SSL_free) X(SSL_ctrl) \
    IDENTITY(X) X(SSL_set_hostflags) X(SSL_set_fd) X(SSL_get_fd) \
    X(SSL_connect) X(SSL_read_ex) X(SSL_write_ex) X(SSL_get_error) \
    X(SSL_get_verify_result) X(ERR_clear_error) X(SHA256) X(ERR_peek_error)
#define DECLARE(name) static __typeof__(&name) p_##name;
API(DECLARE)
static pthread_once_t once = PTHREAD_ONCE_INIT;
static uint64_t version;
static void load_ssl(void) {
    static const char library[] = CODEX_SSL_LIBRARY;
    if (library[0] != '/') return;
    void *lib = dlopen(library, RTLD_NOW | RTLD_LOCAL);
    if (!lib) return;
#define LOAD(name) if (!(p_##name = dlsym(lib, #name))) return;
    API(LOAD)
    if ((p_OpenSSL_version_num() >> 28) != OPENSSL_VERSION_MAJOR ||
        !p_OPENSSL_init_ssl(OPENSSL_INIT_NO_LOAD_CONFIG, NULL)) return;
    version = p_OpenSSL_version_num();
}
uint64_t codex_ssl_version(void) {
    pthread_once(&once, load_ssl);
    return version;
}
int32_t codex_ssl_digest(const uint8_t *data, size_t n, uint8_t *out, size_t size) {
    return size == 32 && codex_ssl_version() && p_SHA256(data, n, out) != NULL;
}
int32_t codex_ssl_ready(void) {
    if (!codex_ssl_version()) return -1;
    SSL_CTX *ctx = p_SSL_CTX_new(p_TLS_client_method());
    if (!ctx) return -1;
    int ok = p_SSL_CTX_load_verify_locations(ctx, "/etc/ssl/cert.pem", NULL);
    p_SSL_CTX_free(ctx);
    return ok ? 1 : -2;
}
uint64_t codex_ssl_open(uint64_t socket, const char *host, size_t n, const char *ca, size_t m) {
    if (!codex_ssl_version() || socket > INT32_MAX || !n || n > 253 || !m || m > 4095 ||
        memchr(host, 0, n) || memchr(ca, 0, m)) return 0;
    char name[254] = {0}, roots[4096] = {0};
    memcpy(name, host, n);
    memcpy(roots, ca, m);
    int fd = (int)socket, flags = fcntl(fd, F_GETFL);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) return 0;
    int yes = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof yes)) return 0;
    SSL_CTX *ctx = p_SSL_CTX_new(p_TLS_client_method());
    if (!ctx) return 0;
    p_SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    SSL *ssl = NULL;
    if (p_SSL_CTX_ctrl(ctx, SSL_CTRL_SET_MIN_PROTO_VERSION, TLS1_2_VERSION, NULL) &&
        p_SSL_CTX_load_verify_locations(ctx, roots, NULL)) ssl = p_SSL_new(ctx);
    p_SSL_CTX_free(ctx);
    if (!ssl) return 0;
    p_SSL_set_hostflags(ssl, X509_CHECK_FLAG_NEVER_CHECK_SUBJECT | X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
    p_SSL_ctrl(ssl, SSL_CTRL_MODE, SSL_MODE_ENABLE_PARTIAL_WRITE | SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER, NULL);
#if OPENSSL_VERSION_MAJOR >= 4
    int identity = p_SSL_set1_dnsname(ssl, name);
#else
    int identity = p_SSL_set1_host(ssl, name);
#endif
    if (!identity || !p_SSL_ctrl(ssl, SSL_CTRL_SET_TLSEXT_HOSTNAME, TLSEXT_NAMETYPE_host_name, name) ||
        !p_SSL_set_fd(ssl, fd)) {
        p_SSL_free(ssl);
        return 0; // HttpStream still owns fd
    }
    return (uintptr_t)ssl;
}
void codex_ssl_close(uint64_t handle) {
    SSL *ssl = (SSL *)(uintptr_t)handle;
    int fd = p_SSL_get_fd(ssl);
    p_SSL_free(ssl);
    close(fd);
}
// One nonblocking operation, optionally one bounded wait. Positive = progress,
// 0 = clean EOF, -1 = retry same operation, <= -2 = terminal.
static int32_t result(SSL *ssl, int rc, size_t n, int ms) {
    if (rc == 1) return (int32_t)n;
    int error = p_SSL_get_error(ssl, rc);
    if (error == SSL_ERROR_WANT_READ || error == SSL_ERROR_WANT_WRITE) {
        struct pollfd p = {p_SSL_get_fd(ssl), error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT, 0};
        if (ms > 0) poll(&p, 1, ms);
        return -1;
    }
    if (error == SSL_ERROR_ZERO_RETURN) return 0;
    switch (p_SSL_get_verify_result(ssl)) {
    case X509_V_ERR_HOSTNAME_MISMATCH: return -3;
    case X509_V_ERR_CERT_HAS_EXPIRED: return -4;
    case X509_V_OK:
        if (error == SSL_ERROR_SYSCALL) return -6;
        if (error == SSL_ERROR_SSL && ERR_GET_REASON(p_ERR_peek_error()) == SSL_R_UNEXPECTED_EOF_WHILE_READING) return -6;
        return -2;
    default: return -5;
    }
}
int32_t codex_ssl_handshake(uint64_t h, int32_t ms) {
    SSL *s = (SSL *)(uintptr_t)h;
    p_ERR_clear_error();
    int rc = p_SSL_connect(s);
    return result(s, rc, 1, ms);
}
int32_t codex_ssl_read(uint64_t h, uint8_t *data, size_t len, int32_t ms) {
    SSL *s = (SSL *)(uintptr_t)h;
    size_t n = 0;
    p_ERR_clear_error();
    int rc = p_SSL_read_ex(s, data, len, &n);
    return result(s, rc, n, ms);
}
int32_t codex_ssl_write(uint64_t h, const uint8_t *data, size_t len, int32_t ms) {
    SSL *s = (SSL *)(uintptr_t)h;
    size_t n = 0;
    p_ERR_clear_error();
    int rc = p_SSL_write_ex(s, data, len, &n);
    return result(s, rc, n, ms);
}
// DNS-SD delivers callbacks synchronously from ProcessResult, never from another
// thread. The context owns all memory; no Blood pointers survive a call.
#include <dns_sd.h>
#include <arpa/inet.h>
#include <stdlib.h>
struct lookup {
    DNSServiceRef service;
    char answers[8 * INET_ADDRSTRLEN];
    size_t used;
    unsigned count;
    int done;
};
static void found(DNSServiceRef ref, DNSServiceFlags flags, uint32_t interface,
                  DNSServiceErrorType err, const char *name, const struct sockaddr *address,
                  uint32_t ttl, void *context) {
    struct lookup *query = context;
    if (query->done) return;
    if (!err && address && (flags & kDNSServiceFlagsAdd) && address->sa_family == AF_INET) {
        char ip[INET_ADDRSTRLEN];
        if (inet_ntop(AF_INET, &((const struct sockaddr_in *)address)->sin_addr, ip, sizeof ip)) {
            if (query->used) query->answers[query->used++] = ',';
            size_t len = strlen(ip);
            memcpy(query->answers + query->used, ip, len);
            query->used += len;
            query->count++;
        }
    }
    query->done = err || query->count == 8 || !(flags & kDNSServiceFlagsMoreComing);
}
uint64_t codex_ssl_lookup(const char *host, size_t n) {
    if (!n || n > 253 || memchr(host, 0, n)) return 0;
    char name[255] = {0};
    memcpy(name, host, n);
    name[n] = '.';
    struct lookup *query = calloc(1, sizeof *query);
    if (!query) return 0;
    if (DNSServiceGetAddrInfo(&query->service, 0, 0, kDNSServiceProtocol_IPv4, name, found, query)) {
        free(query);
        return 0;
    }
    return (uintptr_t)query;
}
int32_t codex_ssl_resolve(uint64_t h, uint8_t *buf, size_t n) {
    struct lookup *query = (struct lookup *)(uintptr_t)h;
    struct pollfd fd = {DNSServiceRefSockFD(query->service), POLLIN, 0};
    if (fd.fd < 0) return -1;
    int ready = poll(&fd, 1, 40);
    if (!ready) return 0;
    if (ready < 0 || DNSServiceProcessResult(query->service)) return -1;
    if (!query->done) return 0;
    if (!query->used || query->used > n) return -1;
    memcpy(buf, query->answers, query->used);
    return (int32_t)query->used;
}
void codex_ssl_release(uint64_t h) {
    struct lookup *query = (struct lookup *)(uintptr_t)h;
    DNSServiceRefDeallocate(query->service);
    free(query);
}
#else
uint64_t codex_ssl_lookup(const char *name, size_t n) { return 0; }
int32_t codex_ssl_resolve(uint64_t h, uint8_t *buf, size_t n) { return -1; }
void codex_ssl_release(uint64_t h) {}
uint64_t codex_ssl_version(void) { return 0; }
int32_t codex_ssl_ready(void) { return 0; }
int32_t codex_ssl_digest(const uint8_t *p, size_t n, uint8_t *o, size_t m) { return 0; }
uint64_t codex_ssl_open(uint64_t f, const char *h, size_t n, const char *c, size_t m) { return 0; }
void codex_ssl_close(uint64_t h) {}
int32_t codex_ssl_handshake(uint64_t h, int32_t ms) { return -2; }
int32_t codex_ssl_read(uint64_t h, uint8_t *p, size_t n, int32_t ms) { return -2; }
int32_t codex_ssl_write(uint64_t h, const uint8_t *p, size_t n, int32_t ms) { return -2; }
#endif
