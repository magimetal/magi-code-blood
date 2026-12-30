# proctail

Keep the last part of a build log without stopping the build when the buffer fills. Get the raw bytes, the number discarded and the command's exit status. A timeout or cancellation also returns the tail collected so far.

## Install

Use Blood 0.0.27, the supported version. Save this as `package.blood` in an empty directory outside a workspace. Replace `FULL_COMMIT_SHA` with the full commit ID you reviewed. Run `blood pkg lock`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.27"
    caps: [.Clock, .Process, .Scheduler]
    deps: [Dep { name: "proctail", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/proctail"
    }, caps: [.Clock, .Process, .Scheduler] }]
}
```

For an existing project, copy the dependency and allow the same capabilities. The library needs `.Process` to launch and abort the group, `.Clock` for deadlines and `.Scheduler` for cancellation. It uses only the standard library. No transitive grants or FFI opt-in are required.

## Example

Save this as `main.blood` and run `blood run` on macOS. The simulated build writes 128 KiB before its final message on stderr. The collector checks the last six bytes, a failed build, a timeout and cancellation after the first output. It exits silently with status zero on success.

```blood
namespace demo

priv fn build(script: str) -> std.sys.Command {
    let cmd = std.sys.command("/bin/sh")
    cmd.env = .Some([])
    cmd.args = ["-c", script.clone()]
    move cmd
}

pub fn main() -> u8 fails { std.sys.IoError } {
    provide { std.sys.SystemProcess, std.sys.Clock.Live, std.tasks.PoolTasks } {
        let stop = std.tasks.CancelSource.new()
        defer std.tasks.CancelSource.close(move stop)
        let options = proctail.Options {
            stderr: .MergeStdout, limit: 6, deadline_ns: std.sys.Clock.now() + 5_000_000_000
        }
        let verbose = build("/usr/bin/head -c 131072 /dev/zero; printf 'built!' >&2")
        let log = proctail.run(verbose, options, stop.token())?
        if log.end != (.Exited { status: .Code { code: 0 } }) || log.dropped != 131072 { return 1 }
        if std.text.from_utf8_lossy(log.bytes.view_of()) != "built!" { return 2 }
        let failed = proctail.run(build("exit 7"), options, stop.token())?
        if failed.end != (.Exited { status: .Code { code: 7 } }) { return 3 }
        let short = proctail.Options {
            stderr: .Null, limit: 0, deadline_ns: std.sys.Clock.now() + 100_000_000
        }
        let long = build("/bin/sleep 10 & printf started; wait")
        let slow = proctail.run(long, short, stop.token())?
        if slow.end != .TimedOut { return 4 }
        let stopped = proctail.run_observed(long, options, stop.token(), { _ => () }, { _ =>
            stop.cancel()
            .Some(0)
        })?
        if stopped.end != .Cancelled || stopped.dropped != 1 { return 5 }
        0
    }
}
```

## API

- `proctail.run(cmd: std.sys.Command, options: Options, cancel: std.tasks.CancelToken) -> Output` borrows its arguments. Set the program, arguments, working directory and environment on `cmd`. As with Blood, `env = .None` inherits the environment and `.Some([])` clears it. Run trusted commands only.
- `Options` requires `limit: u64` in bytes (zero keeps nothing), `stderr: Stderr` (`.MergeStdout` or `.Null`) and `deadline_ns: u64` (absolute monotonic nanoseconds). Each call uses null stdin and captured stdout. These settings override the command's streams. Leave `cmd.timeout_ns` at zero to avoid a second deadline.
- `Output` owns `bytes: std.bytes.Bytes`. Borrow `bytes.view_of()` to decode them. The cut can split a UTF-8 character. `dropped: u64` counts bytes read and discarded from the front, excluding any prefix the observer removed. It cannot count unread pipe data.
- `Output.end: End` is `.Exited { status: std.sys.Exit }` (including nonzero or signal), `.Cancelled` or `.TimedOut`. Only the observed variant can also return `.Rejected`.
- `proctail.run_observed(cmd, options, cancel, mark, first)` calls `mark(Phase)` with `.Spawn` before launch and `.Spawned` on success. It calls `first([u8])` once on the first nonempty read, never on empty output. Return `.Some(n)` to exclude the first n bytes of that read, or `.None` to abort and return `.Rejected` with no output. Reads can be short. Both callbacks run inline and must return promptly.

Both functions need `std.sys.Process`, `std.sys.Clock` and `std.tasks.Tasks`. They propagate `std.sys.IoError` for launch and I/O failures. A nonzero command timeout or an exclusion larger than the first read fails with `.Invalid`.

## Ownership and limits

An expired deadline or cancelled token prevents launch. After launch the caller's task owns the process group. On every structured exit, including errors and normal leader exit, deferred `IoChild.abort` closes pipes, reaps the leader and signals remaining group members. Blood returns no cleanup verdict. Processes that leave the group can survive, as can children after abrupt parent death. This is not a sandbox.

Reads and waits use slices of at most 50 ms. Even under continuous output, the runner probes the leader on elapsed time and once at the deadline. After observing exit, it polls without waiting until the pipe stops yielding data or the drain reaches 1 MiB. It checks that threshold after each complete read, so the last read can take the drain up to 4,095 bytes past it on Blood 0.0.27. The returned tail never exceeds `limit`.

If cancellation interrupts capture, including the drain after leader exit, the result is `.Cancelled` with the partial tail and its dropped-byte count. Once the drain finishes, later cancellation does not replace `.Exited`. Launch, callbacks and cleanup are synchronous, so the deadline is not a hard bound on return time.

The byte limit applies to the result, not peak memory. Capture trims back to the limit after a read crosses twice that limit. Buffer growth can reserve more space. The final trim compacts oversized storage before return. This is a log tail, not a streaming protocol or a guarantee of complete output. Tested on macOS arm64.

## License

Copyright (C) 2026 magimetal and contributors. Extracted from `packages/tools/bash.blood` in [magi-code: Blood Edition](https://github.com/magimetal/magi-code-blood). Distributed under [AGPL-3.0-or-later](LICENSE).
