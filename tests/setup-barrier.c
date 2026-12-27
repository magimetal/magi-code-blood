// Private integrity executable only. No resolver or public socket is used.
#include <arpa/inet.h>
#include <dns_sd.h>
#include <errno.h>
#include <sandbox.h>
#include <sys/event.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int port, events, pending[2];
static _Atomic int held = -1;
static const char *scenario;
static DNSServiceGetAddrInfoReply reply;
static void *owner;
static int queries;

static void mark(char c) {
    if (write(events, &c, 1) != 1) _exit(80);
}

__attribute__((constructor)) static void offline(void) {
    scenario = getenv("SETUP_CASE");
    port = atoi(getenv("SETUP_PORT"));
    events = atoi(getenv("SETUP_EVENTS"));
    char profile[256];
    snprintf(profile, sizeof profile, "(version 1)(allow default)(deny network*)"
        "(allow network-outbound (remote tcp4 \"localhost:%d\"))", port);
    if (sandbox_init(profile, 0, NULL)) _exit(81);
    if (setenv("SETUP_CONFINED", "yes", 1)) _exit(81);
    mark('G');
}

static DNSServiceErrorType lookup(DNSServiceRef *ref, DNSServiceFlags flags, uint32_t index,
        DNSServiceProtocol family, const char *name, DNSServiceGetAddrInfoReply cb, void *context) {
    if (family != kDNSServiceProtocol_IPv4 || strcmp(name, "chatgpt.com.") || pipe(pending)) _exit(82);
    *ref = (DNSServiceRef)pending;
    reply = cb;
    owner = context;
    if (++queries != 1 || strcmp(scenario, "resolve")) {
        if (write(pending[1], "!", 1) != 1) _exit(83);
    } else mark('D');
    return 0;
}
static int descriptor(DNSServiceRef ref) { return pending[0]; }
static void release(DNSServiceRef ref) {
    if (close(pending[0]) || close(pending[1])) _exit(84);
    mark('R');
}
static DNSServiceErrorType answer(DNSServiceRef ref) {
    for (int i = 1; i <= 2; ++i) {
        struct sockaddr_in ip = { .sin_family = AF_INET, .sin_addr.s_addr = htonl(0x01010100 + i) };
        reply(ref, kDNSServiceFlagsAdd | (i == 1 ? kDNSServiceFlagsMoreComing : 0), 0, 0,
              "chatgpt.com.", (struct sockaddr *)&ip, 1, owner);
    }
    return 0;
}

static int dial(int fd, const struct sockaddr *addr, socklen_t size) {
    if (addr->sa_family != AF_INET) _exit(85);
    const struct sockaddr_in *ip = (const struct sockaddr_in *)addr;
    if (ntohs(ip->sin_port) != 443) _exit(86);
    if (ntohl(ip->sin_addr.s_addr) == 0x01010101) {
        mark('1');
        errno = ECONNREFUSED;
        return -1;
    }
    if (ntohl(ip->sin_addr.s_addr) != 0x01010102) _exit(87);
    mark('2');
    if (queries == 1 && !strcmp(scenario, "exhaust")) {
        errno = ECONNREFUSED;
        return -1;
    }
    struct sockaddr_in local = *ip;
    local.sin_port = htons(port);
    local.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int result = connect(fd, (struct sockaddr *)&local, sizeof local);
    if (queries == 1 && !strcmp(scenario, "dial")) {
        if (result != -1 || errno != EINPROGRESS) _exit(88);
        held = fd;
        errno = EINPROGRESS;
    }
    return result;
}
// Hold the completion of a real EINPROGRESS dial, before connect_finish/TLS.
// Do not depend on whether a full listen queue drops SYNs or resets them.
static int queue(int kq, const struct kevent64_s *changes, int n, struct kevent64_s *out,
                 int count, unsigned flags, const struct timespec *timeout) {
    if (n == 1 && held >= 0 && changes[0].ident == (uint64_t)held &&
        changes[0].filter == EVFILT_WRITE && (changes[0].flags & EV_ADD)) {
        struct kevent64_s change = *changes;
        change.flags = (change.flags & ~EV_ENABLE) | EV_DISABLE;
        int result = kevent64(kq, &change, n, out, count, flags, timeout);
        if (result >= 0) mark('T');
        return result;
    }
    return kevent64(kq, changes, n, out, count, flags, timeout);
}
static int closed(int fd) {
    int result = close(fd);
    if (!result && fd == held) { held = -1; mark('C'); }
    return result;
}
#define HOOK(fn, orig) __attribute__((used, section("__DATA,__interpose"))) \
    static const struct { const void *a, *b; } hook_##fn = { fn, orig }
HOOK(lookup, DNSServiceGetAddrInfo);
HOOK(descriptor, DNSServiceRefSockFD);
HOOK(release, DNSServiceRefDeallocate);
HOOK(answer, DNSServiceProcessResult);
HOOK(dial, connect);
HOOK(queue, kevent64);
HOOK(closed, close);
