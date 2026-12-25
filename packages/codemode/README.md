# codemode

Run a JavaScript function body in a child process and answer calls to named Blood functions in the parent. The result contains a JSON return value and any console output. A JavaScript engine crash ends the child instead of taking down the caller.

## Install

Use Blood 0.0.22. For a standalone demo, save this as `package.blood`. Replace `FULL_COMMIT_SHA` with the full SHA of a commit that contains this README, then run `blood pkg lock`. For an existing project, copy the dependency and grant into its configuration. In a workspace, put the grant in `workspace.blood`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.22"
    deps: [Dep { name: "codemode", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/codemode"
    }, caps: [.Clock, .Process, .Scheduler, .Stdio] }]
    grants: [Grant { via: ["codemode", "ps"], caps: [.Clock] }]
}
```

Blood fetches the vendored PsychoScript engine (`ps`) from the same Git revision. It needs a clock, but no file, network or process access. `codemode` needs process, scheduler, clock and stdio capabilities; the demo also reads its own argument list through `std.sys.Env`.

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

## Limits

The child starts with an empty environment. JavaScript can call only the host functions you expose. Those functions run with the parent's privileges, so validate arguments, grant only the access your app needs, and set your own limits and cancellation checks for each callback. The script's time limit does not cover time spent in a host callback. This is not an OS sandbox.

License: [Apache-2.0](LICENSE). Vendored PsychoScript is [MIT](../../vendor/psychoscript/LICENSE).
