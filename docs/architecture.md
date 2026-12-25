# Architecture

magi-code: Blood Edition is a ground-up remake of [magi-code](https://magi-code.app) in Blood. One core drives two front ends: a terminal app and a desktop app.

## Rules

1. **One core, two skins.** Front ends draw the shared `Stage` and pass keys to it. They hold no agent logic. A feature is done when both front ends have it.
2. **One model-facing tool.** The model sees `code_mode`. Scripts call `read`, `edit`, `write` and `bash`.
3. **Native Blood first.** Use `std` and first-party packages before writing code. Add C only when no Blood route exists.
4. **Effects at the edges.** The agent loop needs services for the model, tools, clock and storage. Tests replace them and run offline.
5. **Libraries stand alone.** A reusable package never depends on the app.

## Packages

| Package | Job | Reusable |
| --- | --- | --- |
| `packages/core` | Events, state, agent loop, sessions | No |
| [`codex`](../packages/codex/README.md) | ChatGPT subscription login, token refresh, Responses streaming | Yes |
| [`codemode`](../packages/codemode/README.md) | Runs JavaScript in a child process with host functions | Yes |
| `packages/tools` | `read`, `edit`, `write`, `bash` for scripts | No |
| [`gore`](../packages/gore/README.md) | Blood simulation, and a painter that turns it into pixels | Yes |
| `packages/app` | Everything that both front ends share | No |
| `packages/tui` | Terminal front end on `tui` | No |
| `packages/desktop` | Desktop front end on `ui` and `ui.app` | No |
| [`ps`](../vendor/psychoscript/VENDOR.md) | Vendored PsychoScript JavaScript engine | Upstream |

## Flow

1. A front end gives each key to `Stage.press`. `Stage` holds the prompt, the transcript layout and the lists of sessions and models.
2. `Stage` sends a `Command` to `Engine`. `Engine` runs commands in order in its own task. `Stop` does not wait in that queue.
3. `Engine` answers with `Signal` values. The pump joins them into beats and drives the animation.
4. The front end gives each beat to `Scene.hear` and draws again. With no work and no animation, nothing is drawn.

## Decisions

### Code mode runs in a child process

PsychoScript enforces time and heap limits, but `const o = { get a() { return this.a } }; o.a` overflows the native stack and ends the process with SIGSEGV (seen on Blood 0.0.22). Blood cannot catch that. Each script therefore gets its own child process. The child has no file, network or process access. It asks the parent to run each tool call. The parent must pass an explicit environment, because a child inherits the full environment by default.

`bash` runs with the user's privileges. Code mode is not a sandbox for tools.

The time limit counts only the time that a script computes. Time in a tool call does not count, because `bash` has its own limit.

Every program that uses `codemode` must first test whether argument 0 is `codemode.CHILD_ARG`, and then return `codemode.child_main()`.

### PsychoScript is vendored

`codemode` fetches the vendored engine from the same Git revision. The vendored package is named `ps` to match its public namespace, and it takes `regex` from the Blood release. See [the vendor notes](../vendor/psychoscript/VENDOR.md) for local changes. Drop the copy when upstream can be fetched directly.

### Native TLS

`http.tls` completes TLS 1.3 handshakes with `auth.openai.com` and `chatgpt.com`. Blood's TLS and cryptography are [**unaudited and not for production**](https://github.com/anomalyco/blood/blob/v0.0.22/.github/SECURITY.md), and login tokens travel over them. The transport stays behind the `http.Tls` service so that it can be replaced.

### Sessions are append-only JSON Lines

One event per line. State is rebuilt by replaying events through the same reducer that the live app uses, so a resumed session and a live one cannot differ in logic.

### The desktop window is woken from another thread

`Runner.next` waits for window events. The pump runs in another task, so it posts an empty event through `WakeSys`. This is the only native function that magi-code declares itself.

### The front ends draw different blood

The desktop app draws `gore.Wall` behind the text, over the whole window. `Wall` moves heads of blood down tracks and stores the result as a height map. `Wall.paint` lights the height map and repaints only the tiles that changed. It paints the area behind the text darker.

The terminal app draws `gore.Pool` with `gore.Canvas` in the top rows. Each cell shows two pixels with a half block.

`Pool.pace` sets the speed of `Wall`. The speed changes gradually when work starts or stops. At rest, neither app repaints the blood.
