// Avoid putting the authorization URL (including state) in process arguments.
#include <stddef.h>
#include <stdint.h>
#if defined(__APPLE__)
#include <CoreServices/CoreServices.h>
#include <string.h>
#endif
void magi_open_authorization(const uint8_t *url, size_t n) {
#if defined(__APPLE__)
    static const char prefix[] = "https://auth.openai.com/oauth/authorize?";
    if (n < sizeof prefix || n > 4096 || memcmp(url, prefix, sizeof prefix - 1)) return;
    CFURLRef page = CFURLCreateWithBytes(NULL, url, n, kCFStringEncodingUTF8, NULL);
    if (!page) return;
    // Already displayed for manual opening if Launch Services cannot open it.
    LSOpenCFURLRef(page, NULL);
    CFRelease(page);
#endif
}
