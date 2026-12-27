// Test-only Darwin interposer. Loaded into the disposable integrity fixture only.
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

// stage closes the read/write copy after readback. Cleanup opens it read-only.
// Block only the writer thread, not the control pipe that delivers Stop.
static int staged(int fd) {
    const char *gate = getenv("INTEGRITY_STAGE_FD");
    char path[1024];
    if (!gate || (fcntl(fd, F_GETFL) & O_ACCMODE) != O_RDWR ||
        fcntl(fd, F_GETPATH, path) || !strstr(path, "/.magi-recover-")) return close(fd);
    int result = close(fd);
    if (result) return result;
    struct pollfd p = { atoi(gate), POLLIN, 0 };
    char ack;
    if (write(p.fd, "S", 1) != 1 || poll(&p, 1, 5000) != 1 ||
        read(p.fd, &ack, 1) != 1 || ack != 'R') _exit(91);
    return 0;
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement, *original; } gate_hook = { staged, close };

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
