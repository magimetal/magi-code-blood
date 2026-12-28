# codex

Sign in with a ChatGPT subscription, list models, and stream Codex replies from Blood. The caller owns the conversation, supplies the HTTP services, and chooses where to store tokens. This package uses the ChatGPT Codex backend, not the public OpenAI API-key client.

> Experimental. OpenSSL verifies live TLS and computes PKCE. Integration and Blood dependencies are unaudited. Do not use for production. No fallback to Blood TLS.

## Install

Use Blood 0.0.25. For a standalone demo, save this as `package.blood`. Replace `FULL_COMMIT_SHA` with the full SHA of a commit that contains this README, then run `blood pkg lock`. For an existing project, copy the dependency and grants into its configuration. In a workspace, put the grants in `workspace.blood`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.25"
    deps: [Dep { name: "codex", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/codex"
    }, allow_ffi: true, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }]
    grants: [
        Grant { via: ["codex", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Grant { via: ["codex", "http", "schedule"], caps: [.Clock] }
        Grant { via: ["codex", "http", "tls"], caps: [.Fs] }
        Grant { via: ["codex", "http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

The grants cover Blood's first-party HTTP stack. Only Blood's HTTP manifest requires `.Process`. Codex starts no process. The native `codex_ssl_*` bindings use OpenSSL and DNS-SD. System trust uses /etc/ssl/cert.pem, not personal Keychain certificates.

On Apple silicon macOS install Apple's command line tools and a trusted OpenSSL SDK (tested with Homebrew OpenSSL 4.1.1). From a trusted checkout at the same commit, run this before changing to the consumer directory:

~~~sh
export BLOOD_CC="$PWD/scripts/openssl-cc"
~~~

The wrapper uses `brew --prefix openssl` unless you export an absolute `OPENSSL_PREFIX`. Keep the matching library installed. Use an installed SDK, not copied temporary headers. After changing SDKs use a fresh consumer checkout or a new Blood store slot. See [setup and cache precautions](../../docs/secure-transport.md#setup-and-supported-paths).

## Example

Save as `main.blood` and run `blood run --release`. After dependency resolution the example needs no network or credentials. Exit 2 means transport unavailable (including an unconfigured stub), 1 means request serialization failed its checks and 0 means both checks passed.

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

## Request a speed

Omit `Request.tier` for Standard. The offline example exercises the Fast compatibility rule for missing metadata. For a real request, read `client.identity()` first, require a bound login, then pass that identity to `client.models(cancel, identity)` and `Request.identity`. Use `codex.resolve_tier(speed, model, models)` with that catalog. Keep the original model on the request. Discard offers and reports when the login changes.

Fast uses the advertised ID or legacy `priority`. Only absent tier metadata allows the GPT 5.4+ fallback. Ultrafast requires the exact `ultrafast` ID. Both can cost more. The validated tier sets the Responses body and routing hint together. Read `Answer.reported` only after success. Missing, `default` and `auto` do not confirm a requested tier. No report guarantees faster service.

## Sign in and stream

1. Create a `codex.Client` with `store` set to a dedicated token file in a private directory. Create that directory first. Keep the file out of logs and version control.
2. Call `client.start_login()` and open the returned `Login.url` in a browser. Call `client.finish_login(move login, cancel)` to wait for the browser callback on port 1455, or pass the full redirect URL to `client.finish_pasted(move login, url, cancel)` when the browser is on another machine. Treat the redirect URL as a secret. Consume unused challenges with `codex.Login.discard(move login)`.
3. Get an available model with `client.models(cancel)`. Set `Request.model` from that list and keep `Request.thread` stable for the conversation.
4. Call `client.respond(request, cancel, on_update)`. Use the callback for streaming display. On `.Restart`, discard the partial display from the interrupted attempt. Append the final `Answer.items` to the conversation, including opaque `.Raw` items needed for the next request.

Only a completed answer authorizes a tool call. The client retries the current request on explicit server, rate-limit and interrupted stream signals within the existing four-attempt budget. Each attempt starts with an empty answer. Do not rerun earlier tools or send an extra continuation on `.Restart`.

Match `Failure.Stream { kind }` for a stream failure and use `Failure.text()` for display. The fixed `StreamFault` variants distinguish output limits, filtering, unfinished or invalid tool calls, malformed events, inconsistent completion and unclassified failures. Quota and full context retain their own errors. Never display or persist raw provider error fields.

Use the same providers as the example for network calls. Keep default service URLs, client ID, version and trust path. The fixture's allow_loopback setting is not a live option. Do not pass untrusted URLs, root files or environment overrides. A failed backend check means live requests are unavailable. Local state still works. See [transport decision](../../docs/secure-transport.md).

The package refreshes tokens when needed. Call `client.sign_out()` to remove its local token file. Login holds a nonblocking exclusive credential lock until completion or discard. Refresh waits up to 60 seconds for that lock. If sign-out reports storage busy, wait for the writer and check the current login before retrying. For deferred logout, capture the original identity and call `client.sign_out_if(identity)` instead. The client compares both account and login stamp under the removal lock. A replacement stays signed in. A matching stranded marker can be removed.

License: [Apache-2.0](LICENSE).

Use one private local store and the same client version across processes. Each call pins its original account and login before any refresh wait. Treat `.AccountChanged` and `.Reauthenticate` as terminal. Review the account before explicitly sending a new request; never automatically resubmit prior input after login.

When you queue work, keep the original opaque identity. Call `client.confirm(identity, cancel)` before a later effect and pass the same identity to discovery and Responses. Confirmation waits for a Pending writer without starting a renewal. It doesn't reserve a login. Missing evidence never authorizes reuse. A legacy account without a stamp can use Standard, but cannot establish which explicit login created old history.

For a status display or deadline monitor use `client.observe()`. It returns an identity and state from one observation without waiting for another writer. Refreshing means a writer holds the lock. Check again later. Pending means the marker remained after acquiring the lock. Missing means signed out. Unavailable means the store or lock could not be verified. Neither a matching Pending identity nor a busy writer grants authority.

Use a trusted private directory (0700). New locks start at 0600. A regular, empty, single-link 0644 lock from the old release is narrowed to 0600 under exclusive lock on the same descriptor. Other unsafe modes and linked files fail closed.

The client retains Ready until it has verified the TLS connection and checked cancellation. It then atomically replaces credentials with a private pending record before handing that stream to HTTP. Concurrent callers wait for the writer. If no complete same-account replacement appears, start a new login. `client.sign_in_state()` distinguishes pending from missing. `client.is_signed_in()` returns false for both. Pending can also mean another process is still refreshing. Login replaces this record and sign-out removes it. Never restore an older file to retry refresh.

An unreadable or corrupt record reports Unavailable. Storage failures identify the failed operation without printing a path. If a directory sync fails, the replacement or removal may already be visible. Check current state after fixing storage. Only failures before Pending publication preserve the old record by construction. See [recovery outcomes](../../docs/secure-transport.md#credential-continuity-and-recovery).
