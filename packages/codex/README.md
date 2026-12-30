# codex

Sign in with a ChatGPT subscription, list models, and stream Codex replies from Blood. The caller owns the conversation, supplies the HTTP services, and chooses where to store tokens. This package uses the ChatGPT Codex backend, not the public OpenAI API-key client.

> Experimental. OpenSSL verifies live TLS and computes PKCE. Integration and Blood dependencies are unaudited. Do not use for production. No fallback to Blood TLS.

## Install

This package supports Blood 0.0.27. For a standalone demo, save this as `package.blood` in an empty directory outside a workspace. Replace `FULL_COMMIT_SHA` with the full commit ID from the revision you are reading. Run `blood pkg lock`. For an existing project, copy the dependency and grants into its configuration. In a workspace, put the grants in `workspace.blood`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.27"
    caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler]
    deps: [Dep { name: "codex", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/codex"
    }, allow_ffi: true, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }]
    grants: [
        Grant { source: .Blood, via: ["codex", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Grant { source: .Blood, via: ["codex", "http", "schedule"], caps: [.Clock] }
        Grant { source: .Blood, via: ["codex", "http", "tls"], caps: [.Fs] }
        Grant { source: .Blood, via: ["codex", "http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

The client needs a clock and scheduler for retries and cancellation, filesystem access for credentials, randomness for login and network access for requests. Blood's HTTP stack also requires `.Process`. Codex starts no process. Keep the transitive grants for HTTP, scheduling and TLS even for the offline example.

Review [secure.c](secure.c) before granting `allow_ffi`. The native `codex_ssl_*` bindings use OpenSSL and macOS DNS-SD. Live connections require IPv4 and use `/etc/ssl/cert.pem`, not personal Keychain certificates.

On Apple silicon macOS install Apple command line tools and run `brew install openssl`. Set `export BLOOD_CC="/absolute/path/to/trusted/checkout/scripts/openssl-cc"` before building the consumer. Use the executable script from the same commit. It gets the installation prefix from Homebrew at build time. Use OpenSSL 3 or 4. Without configuration, local builds use an unavailable stub and this example exits 2.

Use an installed SDK for Git dependencies. Blood checks native header locations for external packages. It rejected OpenSSL headers copied under a temporary directory even though they worked for local workspace builds.

## Example

Save as `main.blood` and run `blood run`. This builds a request locally. It needs no sign-in and makes no network calls.

```blood
namespace demo

pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks, codex.Secure, codex.Verified(codex.SYSTEM_CA) } {
        if !codex.live_ready() { return 2 }
        let request = codex.Request {
            model: "gpt-5.4"
            tier: codex.resolve_tier(.Fast, "gpt-5.4", [])
            instructions: "Answer briefly."
            thread: "example-thread"
            items: [.User { text: "Hello" }]
        }
        if !request.body().contains("priority") { return 1 }
        request.tier = .None
        if request.body().contains("service_tier") { 1 } else { 0 }
    }
}
```

## Public API

Use `Client` for login, discovery and replies. For offline work, pass catalog JSON to `parse_models`. Inspect `Model.name` and `Model.efforts`, or serialize input with `Item.wire()` and `Request.body()`. Supply valid JSON for `Request.tools` and preserve provider data in `.Raw`.

Helpers that call the network methods can declare `needs { codex.Web, std.sys.Fs }`. Install `Secure` and `Verified` at the executable root as shown above. Leave native handles and credential writes to the client. Never log `Tokens` or serialized credentials.

## Request a speed

Omit `Request.tier` for Standard. The offline example exercises the Fast compatibility rule for missing metadata. For a real request, read `client.identity()` first, require a bound login, then pass that identity to `client.models(cancel, identity)` and `Request.identity`. Use `codex.resolve_tier(speed, model, models)` with that catalog. Keep the original model on the request. Discard offers and reports when the login changes.

Fast uses the advertised ID or legacy `priority`. Only absent tier metadata allows the GPT 5.4+ fallback. Ultrafast requires the exact `ultrafast` ID. Both can cost more. The validated tier sets the Responses body and routing hint together. Read `Answer.reported` only after success. Missing, `default` and `auto` do not confirm a requested tier. No report guarantees faster service.

## Sign in and stream

1. Create a `codex.Client` with `store` set to a dedicated token file in a private directory. Create that directory first. Keep the file out of logs and version control.
2. Call `client.start_login()` and open the returned `Login.url` in a browser. Call `client.finish_login(move login, cancel)` to wait for the browser callback on port 1455, or pass the full redirect URL to `client.finish_pasted(move login, url, cancel)` when the browser is on another machine. Treat the redirect URL as a secret. Consume unused challenges with `codex.Login.discard(move login)`.
3. Get an available model with `client.models(cancel)`. Set `Request.model` from that list and keep `Request.thread` stable for the conversation.
4. Call `client.respond(request, cancel, on_update)`. Use the callback for streaming display. On `.Restart`, discard the partial display from the interrupted attempt. Append the final `Answer.items` to the conversation, including opaque `.Raw` items needed for the next request.

Only a completed answer authorizes a tool call. The client allows `MAX_ATTEMPTS` attempts (four) for transient faults such as server errors, rate limits and interrupted streams. A 401 can also trigger one token refresh and replay. Each attempt starts with an empty answer. Do not rerun earlier tools or send an extra continuation on `.Restart`.

Match `Failure.Stream { kind }` for a stream failure and use `Failure.text()` for display. The fixed `StreamFault` variants distinguish output limits, filtering, unfinished or invalid tool calls, malformed events, inconsistent completion and unclassified failures. Quota and full context retain their own errors. Never display or persist raw provider error fields.

Use the same providers as the example for network calls. Keep default service URLs, client ID, version and trust path. The fixture's allow_loopback setting is not a live option. Do not pass untrusted URLs, root files or environment overrides. A failed backend check means live requests are unavailable. Local state still works. See [transport decision](../../docs/secure-transport.md).

The package refreshes tokens when needed. Call `client.sign_out()` to remove its local token file. Login holds a nonblocking exclusive credential lock until completion or discard. Refresh waits up to 60 seconds for that lock. If sign-out reports storage busy, wait for the writer and check the current login before retrying. For deferred logout, capture the original identity and call `client.sign_out_if(identity)` instead. The client compares both account and login stamp under the removal lock. A replacement stays signed in. A matching stranded marker can be removed.

## Credential storage

Use one private local store and the same client version across processes. Each call pins its original account and login before any refresh wait. Treat `.AccountChanged` and `.Reauthenticate` as terminal. Review the account before explicitly sending a new request; never automatically resubmit prior input after login.

When you queue work, keep the original opaque identity. Call `client.confirm(identity, cancel)` before a later effect and pass the same identity to discovery and Responses. Confirmation waits for a Pending writer without starting a renewal. It doesn't reserve a login. Missing evidence never authorizes reuse. A legacy account without a stamp can use Standard, but cannot establish which explicit login created old history.

For a status display or deadline monitor use `client.observe()`. It returns an identity and state from one observation without waiting for another writer. Refreshing means a writer holds the lock. Check again later. Pending means the marker remained after acquiring the lock. Missing means signed out. Unavailable means the store or lock could not be verified. Neither a matching Pending identity nor a busy writer grants authority.

Use a trusted private directory (0700). New locks start at 0600. A regular, empty, single-link 0644 lock from the old release is narrowed to 0600 under exclusive lock on the same descriptor. Other unsafe modes and linked files fail closed.

The client retains Ready until it has verified the TLS connection and checked cancellation. It then atomically replaces credentials with a private pending record before handing that stream to HTTP. Concurrent callers wait for the writer. If no complete same-account replacement appears, start a new login. `client.sign_in_state()` distinguishes pending from missing. `client.is_signed_in()` returns false for both. Pending can also mean another process is still refreshing. Login replaces this record and sign-out removes it. Never restore an older file to retry refresh.

An unreadable or corrupt record reports Unavailable. Storage failures identify the failed operation without printing a path. If a directory sync fails, the replacement or removal may already be visible. Check current state after fixing storage. Only failures before Pending publication preserve the old record by construction. See [recovery outcomes](../../docs/secure-transport.md#credential-continuity-and-recovery).

License: [Apache-2.0](LICENSE).
