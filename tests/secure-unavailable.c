// Compile the production fallback even when the SDK can find OpenSSL.
#include <stdint.h>
#include <stddef.h>
#undef __APPLE__
#include "../packages/codex/secure.c"

int main(void) {
    return codex_ssl_ready() || codex_ssl_version() || codex_ssl_open(0, NULL, 0, NULL, 0);
}
