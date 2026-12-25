# codex

Sign in with a ChatGPT subscription, list models, and stream Codex replies from Blood. The caller owns the conversation, supplies the HTTP services, and chooses where to store tokens. This package uses the ChatGPT Codex backend, not the public OpenAI API-key client.

> Blood's TLS and cryptography are [unaudited](https://github.com/anomalyco/blood/blob/v0.0.22/.github/SECURITY.md). Do not use this package in production.

## Install

Use Blood 0.0.22. For a standalone demo, save this as `package.blood`. Replace `FULL_COMMIT_SHA` with the full SHA of a commit that contains this README, then run `blood pkg lock`. For an existing project, copy the dependency and grants into its configuration. In a workspace, put the grants in `workspace.blood`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.22"
    deps: [Dep { name: "codex", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/codex"
    }, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }]
    grants: [
        Grant { via: ["codex", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Grant { via: ["codex", "http", "schedule"], caps: [.Clock] }
        Grant { via: ["codex", "http", "tls"], caps: [.Fs] }
        Grant { via: ["codex", "http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

The grants cover Blood's first-party HTTP stack. `codex` itself starts no processes. It passes the `.Process` capability through because Blood 0.0.22's `http` manifest declares it.

## Example

Save as `main.blood` and run `blood run`. This builds a request locally. It needs no sign-in and makes no network calls.

```blood
namespace demo

pub fn main() -> u8 {
    let request = codex.Request {
        model: "example-model"
        instructions: "Answer briefly."
        thread: "example-thread"
        items: [.User { text: "Hello" }]
    }
    if request.body().contains("Hello") { 0 } else { 1 }
}
```

## Sign in and stream

1. Create a `codex.Client` with `store` set to a dedicated token file in a private directory. Create that directory first. Keep the file out of logs and version control.
2. Call `client.start_login()` and open the returned `Login.url` in a browser. Call `client.finish_login(login, cancel)` to wait for the browser callback on port 1455, or pass the full redirect URL to `client.finish_pasted(login, url, cancel)` when the browser is on another machine. Treat the redirect URL as a secret.
3. Get an available model with `client.models(cancel)`. Set `Request.model` from that list and keep `Request.thread` stable for the conversation.
4. Call `client.respond(request, cancel, on_update)`. Use the callback for streaming display. On `.Restart`, discard the partial display from the interrupted attempt. Append the final `Answer.items` to the conversation, including opaque `.Raw` items needed for the next request.

For network operations, provide `http.Tls` and `http.HostLookup` alongside the standard host and task services. To try Blood's `http.DnsLookup` and `http.tls.Live` layers, add `http` and `http.tls` as direct `.Blood` dependencies with the same capabilities as `codex`. Remove the `["codex", "http"]` grant and start the other grant paths with `"http"` instead of `"codex", "http"`. Run `blood pkg lock` again.

The package refreshes tokens when needed. Call `client.sign_out()` to remove its local token file.

License: [Apache-2.0](LICENSE).
