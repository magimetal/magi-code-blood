// Capability experiment only. No command, descriptor, path or bookmark protocol.
#import <Foundation/Foundation.h>
#import <Security/Security.h>
#import <xpc/xpc.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>

#define SERVICE "app.magi.blood.probe.files"

// Use the actual peer checked by XPC on every message. Pin the executable
// from this sealed test bundle, not a PID or an identifier from the sender.
// Ad hoc seals detect substitution, not a malicious replacement of BOTH ends.
static BOOL requirePeer(xpc_connection_t connection, NSURL *url) {
    SecStaticCodeRef code = NULL;
    if (SecStaticCodeCreateWithPath((__bridge CFURLRef)url, 0, &code)) return NO;
    CFDictionaryRef info = NULL;
    OSStatus status = SecStaticCodeCheckValidity(code, kSecCSStrictValidate | kSecCSCheckNestedCode, NULL);
    if (!status) status = SecCodeCopySigningInformation(code, kSecCSSigningInformation, &info);
    CFRelease(code);
    if (status || !info) return NO;
    NSDictionary *fields = CFBridgingRelease(info);
    NSData *digest = fields[(__bridge NSString *)kSecCodeInfoUnique];
    if (digest.length != 20) return NO;
    NSMutableString *rule = [NSMutableString stringWithString:@"cdhash H\""];
    const unsigned char *p = digest.bytes;
    for (NSUInteger i = 0; i < digest.length; ++i) [rule appendFormat:@"%02x", p[i]];
    [rule appendString:@"\""];
    return !connection || !xpc_connection_set_peer_code_signing_requirement(connection, rule.UTF8String);
}

#ifdef HELPER
static BOOL denied(void) {
    int fd = open(SENTINEL, O_RDONLY | O_NOFOLLOW);
    if (fd >= 0) { close(fd); return NO; }
    if (errno != EPERM && errno != EACCES) return NO;
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return NO;
    struct sockaddr_in addr = {.sin_len=sizeof(addr), .sin_family=AF_INET,
        .sin_port=htons(PORT), .sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
    BOOL blocked = connect(sock, (struct sockaddr *)&addr, sizeof(addr)) == -1 &&
                   (errno == EPERM || errno == EACCES);
    close(sock);
    return blocked;
}

static void acceptPeer(xpc_connection_t peer) {
    NSURL *app = NSBundle.mainBundle.bundleURL;
    for (int i = 0; i < 3; ++i) app = app.URLByDeletingLastPathComponent;
    if (!requirePeer(peer, app)) _exit(65);
    xpc_connection_set_event_handler(peer, ^(xpc_object_t request) {
        if (xpc_get_type(request) != XPC_TYPE_DICTIONARY || xpc_dictionary_get_count(request) != 1 ||
            !xpc_dictionary_get_bool(request, "probe")) { xpc_connection_cancel(peer); return; }
        xpc_object_t reply = xpc_dictionary_create_reply(request);
        if (!reply) { xpc_connection_cancel(peer); return; }
        NSString *home = NSHomeDirectory();
        NSString *path = [home stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        BOOL own = [home containsString:@"/Containers/" SERVICE "/Data"] &&
            [@"test" writeToFile:path atomically:NO encoding:NSUTF8StringEncoding error:NULL] &&
            [NSFileManager.defaultManager removeItemAtPath:path error:NULL];
        xpc_dictionary_set_bool(reply, "denied", denied());
        xpc_dictionary_set_bool(reply, "container", own);
        xpc_dictionary_set_bool(reply, "system", access("/System/Library/CoreServices/SystemVersion.plist", R_OK) == 0);
        xpc_connection_send_message(peer, reply);
        xpc_connection_send_barrier(peer, ^{ exit(0); });
    });
    xpc_connection_activate(peer);
}

int main(void) { alarm(6); xpc_main(acceptPeer); }
#else
int main(int argc, char **argv) {
    @autoreleasepool {
        alarm(8);
        NSURL *app = NSBundle.mainBundle.bundleURL;
        NSURL *helper = [app URLByAppendingPathComponent:@"Contents/XPCServices/" SERVICE ".xpc"];
        if (!requirePeer(NULL, app) || !requirePeer(NULL, helper)) return 65;
        if (argc == 2 && !strcmp(argv[1], "seal")) return 0;
        if (argc != 1) return 64;
        xpc_connection_t connection = xpc_connection_create(SERVICE, NULL);
        if (!connection || !requirePeer(connection, helper)) _exit(65);
        xpc_connection_set_event_handler(connection, ^(xpc_object_t event) {
            if (xpc_get_type(event) == XPC_TYPE_ERROR) xpc_connection_cancel(connection);
        });
        xpc_connection_activate(connection);
        xpc_object_t request = xpc_dictionary_create_empty();
        xpc_dictionary_set_bool(request, "probe", true);
        xpc_object_t reply = xpc_connection_send_message_with_reply_sync(connection, request);
        if (xpc_get_type(reply) != XPC_TYPE_DICTIONARY || xpc_dictionary_get_count(reply) != 3) return 66;
        pid_t pid = xpc_connection_get_pid(connection);
        if (pid <= 1 || pid == getpid() || !xpc_dictionary_get_bool(reply, "denied")) return 67;
        printf("helper=%d own_container=%d system_read=%d unrelated_read=denied network=denied\n",
               pid, xpc_dictionary_get_bool(reply, "container"), xpc_dictionary_get_bool(reply, "system"));
        xpc_connection_cancel(connection);
        return 0;
    }
}
#endif
