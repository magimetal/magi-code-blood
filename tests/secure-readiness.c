// Exercise the real loader. Faults affect this process only.
#include "../packages/codex/secure.c"

static int no_roots(SSL_CTX *ctx, const char *file, const char *dir) {
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2 || CODEX_SSL_LIBRARY[0] != '/') return 1;
    if (strcmp(CODEX_SSL_LIBRARY, argv[1])) return codex_ssl_ready() == -1 ? 0 : 1;
    if (codex_ssl_ready() != 1) return 1;
    p_SSL_CTX_load_verify_locations = no_roots;
    return codex_ssl_ready() == -2 ? 0 : 1;
}
