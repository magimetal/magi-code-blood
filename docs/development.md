# Development

Read [the architecture](architecture.md) first. Its rules decide where code belongs.

## Commands

Run these in the root of the repository. The toolchain version is pinned in `workspace.blood`.

```sh
blood test packages          # every test of our packages
blood test gore              # tests of one package
blood check                 # finish gate: types and capabilities, including untested code
blood lint                  # finish gate: lint the workspace
```

`blood lint` also reports findings in downloaded packages. Fix only those in `packages/`.

Run the narrowest relevant tests as you edit. Before you finish, run the workspace check and lint, then build and start the affected binaries. For a fresh optimized test run, use `BLOOD_NO_VERDICT_CACHE=1 blood test packages --release --guard`; rerun any deterministic fiber tests it refuses with `blood test --engine vm`. The tests need no network and no sign-in.

## Where a change belongs

| Change | Place |
| --- | --- |
| Slash command | `packages/app/command.blood`, then `engine.blood` or `scene.blood` |
| Key that both apps use | `Stage.press` in `packages/app/stage.blood` |
| Function for scripts | `packages/tools`, with its line in `TOOL_DESCRIPTION` |
| Model request or reply | `packages/codex` and `packages/app/model.blood` |
| Saved event | `packages/core/event.blood`; old session files must still load |
| Look of one app | `packages/tui` or `packages/desktop` |
| Blood | `packages/gore` |

## Capabilities

Each `package.blood` lists what its code may reach, such as files or the network. Keep these lists short. Explain a new capability or native function in the change that adds it.

## Check packages before sharing

[`codex`](../packages/codex/README.md), [`codemode`](../packages/codemode/README.md), and [`gore`](../packages/gore/README.md) can be fetched from Git without either app. Their READMEs contain the dependency grants and examples that consumers need.

Run the distribution check against the commit you plan to share:

```sh
sh scripts/check-package-distribution.sh HEAD
```

The check installs each package from a local Git clone into a separate temporary project, then builds and runs its README example. It tests the specified commit, not uncommitted edits. The examples run without credentials or network calls. Blood may fetch its first-party dependencies if they are not cached.

## Execution integrity

Run the native lane on Apple silicon macOS with Python 3, Blood 0.0.22 and [Homebrew OpenSSL](secure-transport.md). Leave loopback port 1455 free. No account or trust-store changes.

~~~sh
mkdir -p dist
blood build integrity.main --release -o dist/integrity
python3 -B scripts/check-https.py -v
python3 -B scripts/check-integrity.py -v
~~~

Keep the compiler's usual environment. The runner gives each test process a disposable project, separate home and state directories and a minimal environment. Its loopback server supplies synthetic tokens and streamed responses. It checks request bodies, closed connections, JSONL, process IDs and files written by host actions. Each process has an external deadline. Use `-k cancel` or `-k route` to repeat cancellation cases.

The regular package tests inject journal failures with MemFs. Run only the fiber tests refused by the guarded native run with `blood test --engine vm 'fully qualified test name'`. The VM does not run native process fixtures.

## Execution controls verification

Run the native lane above with `-k control` to repeat writer, settings, grant, deadline and recovery tests. Two independent Engine processes share disposable storage only when testing contention. Commands and acknowledgements on pipes form readiness barriers. See [platform boundaries](execution-controls.md).

macOS: after building release binaries, run the [Seatbelt checks and measurements](isolation.md#verification). The native CI lane probes the fixture and both real launchers. Missing backend is a test failure there. Keep app storage, HOME, skill roots and projects disposable. Do not sign in.

## Context verification

Blood 0.0.22 resolves one `magi_tokenizer` dependency from `packages/app`. Use `blood pkg fetch` in a clean checkout, then `blood check`. Add `--frozen` to the three release builds. Check `git diff --exit-code -- package.lock`. The [published tag](https://github.com/magimetal/magi-tokenizer/tree/bab9fafb1ffb8ec37def9616e9f391f4937727d3/blood) pins 0.2.0 at path `blood`. Upstream CI owns vocabulary generation and six-encoding tests. App tests cover tokenizer contracts and planner parity. No separate tokenizer checkout or test target here.

Run `python3 -B scripts/check-https.py -k test_context -v` and `python3 -B scripts/check-context-ui.py dist/magi-code-blood`. The first set also runs in the full offline HTTPS lane. The second uses a disposable PTY for scoped Local confirmation, reset, Ctrl-K, paste, deletion and external settings. Check desktop separately with disposable HOME, project and MAGI_CODE_BLOOD_HOME: save a Session Local ceiling, reopen, check the source, reset and confirm. For measurements run `INTEGRITY_FIXTURE=isolated dist/integrity context-probe`. See [fixture definitions, sample columns and limitations](context.md). Do not use account data for calibration.

## Sandbox checks

Run from the repository root. Keep installation media, signing identities and real credentials out of CI. These probes are not shipping launchers. The minimum build target for the native probes is macOS 15 on Apple silicon. Local observations: macOS 27.0.1, SDK 27.0. A successful compile does not verify an older OS.

After building the private interactive actor as below:

~~~sh
python3 -B scripts/check-interactive.py --isolated refusal
python3 -B scripts/check-interactive.py --isolated positive
python3 -B scripts/probe-xpc.py
~~~

The first two commands require different outcomes, not interchangeable passes. The positive job must fail on nested refusal. Run both adapters. Never launch the private actor directly. The driver now requires same-port IPv6 and wrong-port IPv4 denial in the guard and a descendant. It verifies one allowed guard connection and counts HTTP separately. ToolStep has no durable ordinal, so the review check derives ordinal 1 for the single operation in each call. Compare exact call, turn and status. A local context sentinel must not appear in captured requests or journal.

The XPC probe signs an ad hoc client and private helper outside the repository, verifies both and tests missing, corrupt and wrong signed helpers. Only the helper gets com.apple.security.app-sandbox. No network or file entitlements. Objective-C exposes the native bundle, Security and XPC peer APIs without adding app grants. It accepts only a fixed probe, not project data or paths. On a disposable Mac account only, add --disposable-account to launch the helper and observe container and system access, unrelated file denial, loopback denial and exit. HOME alone does not redirect OS-managed app containers. Do not reuse the account. This is not a file operation or a workspace grant.

Build the standalone Swift probe in a disposable directory. Swift calls the Apple Virtualization framework directly. It has no command channel or download code. Check the source and independent digest of a local Apple restore image first. Use a fresh path, not an existing VM.

~~~sh
out=$(mktemp -d)
xcrun swiftc -parse-as-library -target arm64-apple-macos15 -module-cache-path "$out/swift" scripts/probe-virtualization.swift -o "$out/vz"
codesign -s - -f --entitlements scripts/virtualization.entitlements "$out/vz"
codesign --verify --strict "$out/vz"
TMPDIR="$out" "$out/vz" "$IPSW"
~~~

The only entitlement is com.apple.security.virtualization. No argument → exit 2 on a capable host. Invalid media → exit 1. Compatible media enables a configuration check with temporary auxiliary storage and an empty 64 GiB sparse disk. Delete the disposable output directory after use. No guest installation, tool provisioning, approved snapshot or import path exists. Never grant real host access to compensate for missing features. See [capability matrix](isolation.md#production-gate).

## Interactive frontend verification

Use macOS with sandbox-exec. Fetch packages first. From a checked workspace with frozen release binaries and dist/integrity, run:

```sh
blood test tests/interactive
blood lint tests/interactive
blood build interactive.main --release -o dist/interactive --frozen
python3 -B scripts/check-interactive.py
python3 -B scripts/check-interactive.py --idle 60
INTEGRITY_FIXTURE=isolated dist/integrity paste-probe
python3 -B scripts/probe-frontend.py /absolute/path/to/built-parent .
```

Never run dist/interactive directly or give a shipping app fixture state. The harness checks binary identity before writing synthetic credentials. Each UI process inherits a restricted network profile and must pass both connection probes before startup. Missing restrictions, wrong routes, failed assertions and timeouts are failures. Do not relax containment to make a worker start. See [scope and limits](frontend-measurements.md).

Before installing synthetic state, the harness probes the real worker under the inherited restriction. Exit 71 with the specific sandbox installation error selects the refusal case. A valid worker offer selects the positive case. An unknown failure stops the run. Do not treat a refusal pass as a successful Isolated edit.

The private observer emits numeric event markers only on existing work. Shipping roots provide a no-op layer. Timing arrays contain sample count, median and maximum in milliseconds. Idle checks exclude observer bytes, require a live process, and reject a redundant draw even when the displayed fields do not change. The desktop pipe polls for shutdown every 50 ms without posting idle UI events. The second destination acknowledgement in the switch case waits for draft presentation, with a three-second watchdog.

For a manual foreground check, run `python3 -B scripts/check-interactive.py --window`. Verify the printed PID owns the fixture window before typing. Follow the prompts: `/model ` with trailing space, Return, wait for discovery, Esc, `go` and Return. Check the synthetic src proposal. Press Ctrl-R then Ctrl-Y separately for Inspect and for mutation. Close only that window after the harness confirms the edit. Do not sign in. If identity is unclear, interrupt the harness.

## File review verification

Blood 0.0.22 supplies `diff` to magi.tools. It declares no capabilities. The resolver requires FFI permission for its ten callback exports. The manifest lists those exact symbols; no new native source or library. Production uses Blood unified formatting and row parsing. Tests reconstruct supported changes with `apply_unified`. Never install a displayed patch.

After frozen release builds, run `python3 -B scripts/check-integrity.py -v -k test_review -k test_isolation`, `python3 -B scripts/check-https.py -v -k test_context_review_control` and both full suites. Run `python3 -B scripts/probe-review.py` from the checkout containing dist/integrity. It uses disposable actors and prints timings, sampled resident memory and raw patch sizes only. See [release evidence](review-measurements.md).

Never put synthetic authentication in a shipping launcher environment. `serve_live` restores production endpoints regardless of the setup client. For interactive loopback tests, use a separate test-only build that explicitly runs `serve` under the fixture CA and a verified loopback-only client. Confirm loopback capture before interaction. Do not modify system trust.
