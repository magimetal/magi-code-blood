# codemode

Run a JavaScript function body in a child process and answer calls to named Blood functions in the parent. The result contains a JSON return value and any console output. A JavaScript engine crash ends the child instead of taking down the caller.

## Install

This package supports Blood 0.0.27. For a standalone demo, save this as `package.blood` in an empty directory outside a workspace. Replace `FULL_COMMIT_SHA` with the full commit ID from the revision you are reading. Run `blood pkg lock`. For an existing project, copy the dependency and grant into its configuration. In a workspace, put the grant in `workspace.blood`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.27"
    caps: [.Clock, .Env, .Process, .Scheduler, .Stdio]
    deps: [Dep { name: "codemode", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/codemode"
    }, caps: [.Clock, .Process, .Scheduler, .Stdio] }]
    grants: [Grant { via: ["codemode", "ps"], source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        path: "vendor/psychoscript"
    }, caps: [.Clock] }]
}
```

Blood fetches the vendored PsychoScript engine (`ps`) from the same Git revision. Keep the revision on the dependency only. The grant names the sibling path and allows only the clock. Its first-party `regex` dependency needs no capabilities. `codemode` uses processes and stdio for the child, and the scheduler and clock for cancellation and time limits. Only the demo needs `.Env` to read its arguments. No FFI opt-in is required.

## Example

Save as `main.blood` and run `blood run`. Handle `CHILD_ARG` before any other app setup. Standard output in child mode is reserved for its messages to the parent.

```blood
namespace demo

pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks } {
        if (std.sys.Env.arg(0) ?? "") == codemode.CHILD_ARG { return codemode.child_main() }
        std.sys.Process.ignore_sigpipe()
        let stop = std.tasks.CancelSource.new()
        defer std.tasks.CancelSource.close(move stop)
        let options = codemode.Options { functions: ["greeting"] }
        let end = codemode.run("return greeting()", options, stop.token(), { (name: str, _args: str) -> codemode.Reply =>
            if name == "greeting" { codemode.Reply.text("Hello from Blood") }
            else { codemode.Reply.error("Unknown function") }
        })
        if end is .Done { value, .. } {
            if value == "\"Hello from Blood\"" { return 0 }
        }
        1
    }
}
```

The callback receives the function name and its arguments as a JSON array. Use `Reply.value` for valid JSON, `Reply.text` for a string, or `Reply.error` to throw an error in the script. An empty `Options.program` runs the current executable as the child. If you supply a different executable, it must handle the same child argument.

## Results and limits

Match `End.Done` or `End.Failed` for ordered console logs and the JSON value or error message. An empty value means the script returned nothing. `End.Cancelled` carries neither logs nor a result. To observe process startup, call `run_observed` with a phase callback before the host callback. `.Spawned` means the process started, not that JavaScript is ready.

`Options` defaults to 10 seconds of child time, a 256 MiB engine heap limit and 16 MiB per child message, including the newline. Set `compute_ms`, `max_heap_bytes` and `max_message_bytes` to suit your workload. The JSON conversion writes `null` beyond `MAX_DEPTH` and uses `MAX_SAFE` for exact whole numbers.

The child starts with an empty environment. JavaScript can call only the host functions you expose. Those functions run with the parent's privileges, so validate arguments, grant only the access your app needs, and set your own limits and cancellation checks for each callback. The script's time limit does not cover time spent in a host callback. This is not an OS sandbox.

License: [Apache-2.0](LICENSE). Vendored PsychoScript is [MIT](../../vendor/psychoscript/LICENSE).
