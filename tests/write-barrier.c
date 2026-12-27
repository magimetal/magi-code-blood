// Test-only Darwin interposer. Loaded into the disposable integrity fixture only.
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static ssize_t partial(int fd, const void *bytes, size_t n, off_t offset) {
    static int injected;
    const char *mode = getenv("INTEGRITY_WRITE");
    char path[1024];
    if (mode && !fcntl(fd, F_GETPATH, path) &&
        strrchr(path, '/') && !strcmp(strrchr(path, '/'), "/source")) {
        if (injected) {
            if (strcmp(mode, "persistent")) return pwrite(fd, bytes, n, offset);
            errno = ENOSPC;
            return -1;
        }
        if (offset == 0 && n > 4) {
            ssize_t wrote = pwrite(fd, bytes, 4, offset);
            if (wrote == 4 && !strcmp(mode, "pause")) raise(SIGSTOP);
            return wrote;
        }
        if (offset == 4) {
            if (!strcmp(mode, "edit") && pwrite(fd, "newer work!!", 12, 0) != 12) _exit(90);
            injected = 1;
            errno = ENOSPC;
            return -1;
        }
    }
    return pwrite(fd, bytes, n, offset);
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement, *original; } hook = { partial, pwrite };
