// Darwin native fixture only. Pause at an exact append boundary until the
// parent observes SIGSTOP and kills the process (external watchdog).
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static ssize_t append(int fd, const void *bytes, size_t n) {
    const char *event = getenv("INTEGRITY_EVENT");
    const char *phase = getenv("INTEGRITY_PHASE");
    char path[1024];
    if (event && phase && n > strlen(event) && !memcmp(bytes, event, strlen(event)) &&
        !fcntl(fd, F_GETPATH, path) && strstr(path, "/sessions/") && strstr(path, ".jsonl")) {
        if (!strcmp(phase, "fail")) {
            errno = ENOSPC;
            return -1;
        }
        size_t count = n - (!strcmp(phase, "torn") ? 1 : 0);
        if (write(fd, bytes, count) == (ssize_t)count) raise(SIGSTOP);
        _exit(91);
    }
    return write(fd, bytes, n);
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement, *original; } hook = { append, write };
