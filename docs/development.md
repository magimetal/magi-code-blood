# Development

Read [the architecture](architecture.md) first. Its rules decide where code belongs.

## Commands

Run `./dev help` from the repository root. Help and `./dev ui --list` need only Python 3 on the development Mac. Follow [Quick start](../README.md#quick-start) once per checkout through `blood pkg fetch`. Check `git diff --exit-code HEAD -- package.lock`. The wrapper disables automatic toolchain downloads and sets `BLOOD_CC` to the repository's OpenSSL wrapper. It respects `OPENSSL_PREFIX`.

Blood 0.0.25 keeps workspace stores and packages in the user cache, not in the checkout. A new worktree need not start cold. After switching from 0.0.22, fetch the committed lock with `blood pkg fetch` rather than updating it. Keep the check before a frozen build: `--frozen` requires locked, offline inputs but still allows cache writes.

Reproduce one problem first. For a session picker regression:

~~~sh
./dev test packages/app/engine.blood -k 'an empty model'
./dev ui --list
./dev ui selection --frontend both
./dev quick
~~~

`./dev test` forwards arguments to `blood test` with normal caching. Try a file without `-k`, a package such as `gore`, `--list` to inspect the selection or `./dev test --failed` after a fix. On Blood 0.0.25 a non-test file selects sibling tests and one-hop callers. Widen with `--all-reaching` for shared behavior. A name that matches nothing exits 2.

| Change | While editing | Before pushing |
| --- | --- | --- |
| Documentation only | Check links and changed examples | `python3 -B scripts/check-markdown.py` and diff checks, no routine builds |
| Package | File or name filter, rerun failures | Quick, wider reach and affected examples |
| Native or provider | Filter the offline suite | Quick, affected regression and release smoke |
| Shared UI or sessions | Pick a group with its restarts | Quick and affected groups on both adapters |
| One adapter | Select its frontend | Quick and smoke the affected release |
| Tooling, workflow or broad refactor | Exercise changed commands and failures | Quick, targeted integration and compare coverage in CI |

Run `./dev quick` once on the candidate. It runs `blood test packages`, `blood check`, a lock diff against HEAD, `blood lint packages`, `git diff --check` and `git diff --cached --check`. Check committed whitespace separately with `git diff --check origin/main...HEAD`. Investigate failures and repeat the smallest useful case.

### Focused builds and journeys

`./dev build tui` checks the workspace and builds only `dist/magi-code-blood` with `--release --frozen`. Other targets are `desktop` (`dist/magi-code-blood-desktop`), `integrity` and `interactive`. Smoke affected apps with disposable HOME, MAGI_CODE_BLOOD_HOME, skill roots and project. Do not sign in.

Native and UI commands normally check and build first. Repeat with `--run-only` **only if you know the executable is current**. This skips all freshness checks. Rebuild after changes to Blood, C, manifests, compiler settings or other inputs, even at the same commit. Never run callback tests concurrently on port 1455, including in another worktree. If busy, report the conflict or run independent work. Leave the listener alone.

~~~sh
./dev native https test_selection_retry_same_id
./dev native --run-only integrity test_route_held_catalog
./dev ui library --frontend terminal
./dev ui --run-only library --frontend desktop
~~~

Both native suites use `dist/integrity`. Give each command one unittest filter. Multiple raw `-k` patterns are alternatives and can hide a typo. The UI harness uses `dist/interactive`. Each invocation runs guard and refusal checks first. `library` exercises signed-out history, `selection` checks stale choices and draft recovery, and `session` checks permissions through expiry. Linked cases run in the listed order. Both adapters run by default. Desktop-only groups require `--frontend desktop`. Omit the group to run all journeys for the chosen adapters.

### Full reproduction and diagnosis

Skip the full local baseline. GitHub runs [three independent macOS jobs](../.github/workflows/ci.yml): Blood and consumers, native and release apps, and interactive verification. Report the exact PR head, what passed locally, the run link and pending results. Do not poll. Before merge, verify all three workers and **Blood checks** on the current merge candidate.

For diagnosis on a supported Mac, `./dev full` fetches dependencies and runs the same stages serially. It reports HEAD and local edits. Only the standalone consumers read committed files instead of the working tree. For just the fresh optimized tests use `BLOOD_NO_VERDICT_CACHE=1 blood test packages --release --guard`. Report refusals separately and use the VM instructions below. The following sections include raw commands for individual checks.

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

Run the native lane on Apple silicon macOS with Python 3, Blood 0.0.25 and [OpenSSL](secure-transport.md#setup-and-supported-paths). Leave loopback port 1455 free. No account or trust-store changes.

Use the Quick start compiler setting for every build, including standalone consumers. The offline certificate fixture needs a recent OpenSSL CLI with both `x509 -not_before` and `-not_after`. It checks support before creating certificates. Neither app runs this command.

~~~sh
export BLOOD_CC="$PWD/scripts/openssl-cc"
mkdir -p dist
blood check
blood build integrity.main --release -o dist/integrity --frozen
python3 -B scripts/check-https.py -v
python3 -B scripts/check-integrity.py -v
~~~

Keep the compiler's usual environment. The runner gives each test process a disposable project, separate home and state directories and a minimal environment. Its loopback server supplies synthetic tokens and streamed responses. It checks request bodies, closed connections, JSONL, process IDs and files written by host actions. Each process has an external deadline. Use `-k cancel` or `-k route` to repeat cancellation cases.

The regular package tests inject journal failures with MemFs. Run only the fiber tests refused by the guarded native run with `blood test --engine vm 'fully qualified test name'`. The VM does not run native process fixtures.

## Local session checks

After building the native harness above, run `python3 -B scripts/check-https.py -v -k library`. These private loopback cases cover the second page, competing leases, substitutions, duplicate IDs, child request order, login changes and independent removal. Run `./dev ui library` for signed-out checks through the PTY and headless desktop. The staging fault tests use MemFs.

For a manual demonstration, point `candidate` at an absolute path to the terminal build. This creates a disposable project and a synthetic two-turn journal. It doesn't read your sessions.

~~~sh
sample=$(mktemp -d)
mkdir -p "$sample/home" "$sample/state/sessions" "$sample/project"
(
  cd "$sample/project" || exit 1
  python3 - <<'PY'
import json, pathlib
rows = [dict(Opened=dict(id="demo", cwd=str(pathlib.Path.cwd()), at_ms=1))]
for n in (1, 2):
    rows += ["TurnStarted", dict(Said=dict(role="User", text=f"question {n}")),
             dict(Said=dict(role="Assistant", text=f"answer {n}")), dict(TurnEnded=dict(end="Done"))]
pathlib.Path("../state/sessions/demo.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows))
PY
  HOME="$sample/home" MAGI_CODE_BLOOD_HOME="$sample/state" "$candidate"
)
~~~

Type a draft. Press Ctrl-B, I, D, then Esc. Press F, Left, Ctrl-Y. The child has only the first turn and the editor still holds the draft. Inspect the demo parent again and remove it with D, Ctrl-Y. Reopen the child. No login is necessary.

## Account continuity checks

Use private loopback fixtures only. Build from the root with the pinned compiler and OpenSSL wrapper as above. Keep port 1455 free. Never use a developer's real home or print request captures.

```sh
blood test packages/codex
blood test packages/app
blood check
blood build integrity.main --release -o dist/integrity --frozen
python3 -B scripts/check-https.py -v -k account -k recovery -k concurrent_rotation -k speed_identity
python3 -B scripts/check-integrity.py -v -k refresh -k route_queued -k route_fresh_origin -k control_grant
blood build interactive.main --release -o dist/interactive --frozen
python3 -B scripts/check-interactive.py
```

The HTTPS fixture checks pre-submit TLS failure, interrupted publication, a second writer, delayed approval, queue order and a stale history choice. Add `-k deadline` for the one-second turn and approval checks against a held writer. Use `-k recovery_legacy -k unsafe_locks` for descriptor migration and `-k delayed_logout -k account_idle` for replacement and idle status. The guarded adapters also observe a writer without submitting any commands. The plain fixture checks the combined send boundary. Both adapters exercise renewal, replacement, explicit continuation, Standard fallback and draft-preserving cancel. These are process and visibility tests, not live-account or power-loss tests.

## Execution controls verification

Run the native lane above with `-k control` to repeat writer, settings, grant, deadline and recovery tests. Use `-k control_cached` to compare the seventh shell dispatch, request count and saved results with and without an input cap. The fixture reports synthetic usage in small replies; it needs no account. Two independent Engine processes share disposable storage only when testing contention. Commands and acknowledgements on pipes form readiness barriers. See [platform boundaries](execution-controls.md).

macOS: after building release binaries, run the [Seatbelt checks and measurements](isolation.md#verification). The native CI lane probes the fixture and both real launchers. Missing backend is a test failure there. Keep app storage, HOME, skill roots and projects disposable. Do not sign in.

## Context verification

Blood 0.0.25 resolves one `magi_tokenizer` dependency from `packages/app`. Use `blood pkg fetch` in a clean checkout, then `blood check`. Add `--frozen` to the three release builds. Check `git diff --exit-code HEAD -- package.lock`. The [published tag](https://github.com/magimetal/magi-tokenizer/tree/bab9fafb1ffb8ec37def9616e9f391f4937727d3/blood) pins 0.2.0 at path `blood`. Upstream CI owns vocabulary generation and six-encoding tests. App tests cover tokenizer contracts and planner parity. No separate tokenizer checkout or test target here.

Run `python3 -B scripts/check-https.py -k test_context -v` and `python3 -B scripts/check-context-ui.py dist/magi-code-blood`. The first set also runs in the full offline HTTPS lane. The second uses a disposable PTY for scoped Local confirmation, reset, Ctrl-K, paste, deletion and external settings. Check desktop separately with disposable HOME, project and MAGI_CODE_BLOOD_HOME: save a Session Local ceiling, reopen, check the source, reset and confirm. For measurements run `INTEGRITY_FIXTURE=isolated dist/integrity context-probe`. See [fixture definitions, sample columns and limitations](context.md). Do not use account data for calibration.

## Guard checks

Each CI worker checks its workspace. The interactive worker runs the default driver on both adapters. Its test-only guard denies wrong-port IPv4 and same-port IPv6 in both parent and descendant. Preflight reports startup, denials, child exit and the final TCP attempt. Only connection refusal or a two-second socket timeout on the reserved, non-listening port counts. Missing evidence or the 18-second harness timeout fails. The live fixture then requires a successful guard connection before the actor starts. Count it separately from HTTP.

Use `--isolated refusal` or `--isolated positive` only for local diagnosis. They require opposite host capabilities. The ordinary suite also tests default project reads and one mutation prompt. The review fixture uses Read = Ask to exercise Inspect before mutation. It checks turn and call identity, derived ordinal, outcomes and private comparison data.

## Interactive frontend verification

Use macOS with sandbox-exec. Fetch packages first. From a checked workspace with frozen release binaries and dist/integrity, run:

```sh
blood check
blood test tests/interactive
blood lint tests/interactive
blood build interactive.main --release -o dist/interactive --frozen
python3 -B scripts/check-interactive.py
python3 -B scripts/check-interactive.py --idle 5
INTEGRITY_FIXTURE=isolated dist/integrity paste-probe
python3 -B scripts/probe-frontend.py /absolute/path/to/built-parent .
```

Never run dist/interactive directly or give a shipping app fixture state. The harness checks binary identity before writing synthetic credentials. Each UI process inherits a restricted network profile and must pass both connection probes before startup. Missing restrictions, wrong routes, failed assertions and timeouts are failures. Do not relax containment to make a worker start. See [scope and limits](frontend-measurements.md).

Before installing synthetic state, the harness probes the real worker under the inherited restriction. Exit 71 with the specific sandbox installation error selects the refusal case. A valid worker offer selects the positive case. An unknown failure stops the run. Do not treat a refusal pass as a successful Isolated edit.

The private observer emits numeric event markers only on existing work. Shipping roots provide a no-op layer. Timing arrays contain sample count, median and maximum in milliseconds. Idle checks exclude observer bytes, require a live process, and reject a redundant draw even when the displayed fields do not change. The desktop pipe polls for shutdown every 50 ms without posting idle UI events. The second destination acknowledgement in the switch case waits for draft presentation, with a three-second watchdog.

For a manual foreground check, run `python3 -B scripts/check-interactive.py --window`. Verify the printed PID owns the fixture window before typing. Follow the prompts: `/model ` with trailing space, Return, wait for discovery, Esc, `go` and Return. Check the synthetic src proposal. Press Ctrl-R then Ctrl-Y separately for Inspect and for mutation. Close only that window after the harness confirms the edit. Do not sign in. If identity is unclear, interrupt the harness.

## Daily performance replay

For M15 start with `./dev ui stream`. Follow the interactive prerequisites above. Use `./dev ui daily` for mixed results, a supervised change and Stop, or `./dev ui pressure` for Stop behind a blocked pump. All three run in the existing interactive lane. No speed threshold. For more shapes on that same build:

~~~sh
./dev ui --run-only stream --turns 2 --events 16
./dev ui --run-only stream --turns 2 --events 1024
./dev ui --run-only stream --turns 200 --events 16
./dev ui --run-only stream --slow
./dev ui --run-only stream --events 4096 --repeat
./dev ui --run-only run
./dev ui --run-only stop-review
./dev ui --run-only queue
./dev ui --run-only selective
./dev ui --run-only --idle 5
~~~

Seed M14 is fixed in [Burst and stream_trial](../scripts/check-interactive.py). Default 200 turns and 1024 text deltas. The split write in block two crosses a UTF-8 scalar, not an SSE event boundary. The first block waits for the actual marker before scrolling it away. Slow holds the pump after the first block until the Unicode edit. Repeat adds two submissions. Only the first has unique paint markers. Read warm pairs as submit to observed journal and counted state (ms), then parent RSS (KiB). Layout and plan triples are count, total and max ms. Live is input offered to layout, not bytes necessarily rewrapped. Edge triples are high outstanding updates, high logical bytes and longest send interval (ms). See [the report](frontend-measurements.md#daily-performance-2026-12-28) for clock and scope limits.

For the paired run use three clean worktrees: BASE at d2044af, TRACE at 0aec12e and the candidate. In each run Quick start through fetch, resetting BLOOD_CC. Build integrity and tui in BASE and candidate, interactive in TRACE and candidate. Use `./dev build` with one target at a time. Do not substitute the shipping apps for interactive. From the candidate with absolute paths in BASE and TRACE:

~~~sh
python3 -B scripts/probe-frontend.py --stream 4096 --processes 3 "$TRACE" "$TRACE"
python3 -B scripts/probe-frontend.py --stream 4096 --processes 10 "$TRACE" .
python3 -B scripts/probe-frontend.py --processes 10 "$BASE" .
python3 -B scripts/measure-controls.py --paired "$BASE/dist/integrity" dist/integrity
blood profile integrity.layout_profile --lines --release --limit 8
~~~

Run the last command in TRACE too. This pure layout profile uses no account, provider or UI. The paired stream driver alternates trial order. Each `trial index side` precedes one fresh guarded process per adapter. Pair side 1 minus side 0 by index and adapter, not line number. Require both outcomes and a successful exit. Discard no failed trials. Compare actual bytes in memory inside a single disposable project. Don't compare request lengths from different temporary paths as if the bodies were identical. The controls command prints four paired samples per shape. Writer time ends at the second actor's acknowledgement, before the first actor reports cancellation.

## File review verification

Blood 0.0.25 supplies `diff` to magi.tools. It declares no capabilities. The resolver requires FFI permission for its ten callback exports. The manifest lists those exact symbols; no new native source or library. Production uses Blood unified formatting and row parsing. Tests reconstruct supported changes with `apply_unified`. Never install a displayed patch.

Run `./dev native integrity test_review`, then `./dev native --run-only integrity test_isolation` and `./dev native --run-only https test_context_review_control` on that build. Leave both full suites to CI. For release measurements run `python3 -B scripts/probe-review.py` from the checkout containing dist/integrity. It uses disposable actors and prints timings, sampled resident memory and raw patch sizes only. See [release evidence](review-measurements.md).

Never put synthetic authentication in a shipping launcher environment. `serve_live` restores production endpoints regardless of the setup client. For interactive loopback tests, use a separate test-only build that explicitly runs `serve` under the fixture CA and a verified loopback-only client. Confirm loopback capture before interaction. Do not modify system trust.

## Distribution checks

2026-12-28. Baseline `d2044af`, retested on `e859d07` after M14 (`e1a71b9`), Blood 0.0.25 (store e480e909), magi_tokenizer 0.2.0. Both builds used the frozen release flags in [Quick start](../README.md#quick-start). One physical machine. Neither the Mac rehearsal nor the Linux container establishes a clean Mac install.

| System | Terminal | Desktop | Codex | Optional Isolated |
| --- | --- | --- | --- | --- |
| macOS 27.0.1 (26A434), native M5 Pro, APFS | Built, signed-out PTY input and restart | Built, window input, resize and restart | OpenSSL 4.1.1, system roots ready, private HTTPS turns on both adapters | Both launcher probes passed. Both guarded adapters refused nested setup (71), no edit or Direct fallback, recovered |
| Ubuntu 24.04.5 arm64 in Docker on Colima, kernel 6.8.0-117, overlay | Built, signed-out PTY input and restart | Built, local input, resize and restart under Xvfb with extra dependencies | Unavailable stub. No guarded turns or Stop test | No backend |
| Intel macOS, other Linux systems, Windows | Untested | Untested | Untested | Untested |

### Repeat on a Mac

Apple command line tools (Clang 21, SDK 27), Blood, Homebrew and OpenSSL were already installed. No setup downloads measured. The shared OpenSSL installation occupied 25,536 allocated KiB. The two executables were 10,186,796 and 11,026,468 bytes respectively. Python 3.15.3 and the OpenSSL CLI were for verification. Fetch verified 24 dependencies without changing the lock in a warm user cache. Repeat with [an explicit SDK](secure-transport.md#setup-and-supported-paths) and run the [consumer check](#check-packages-before-sharing) in each configuration. Both paths here used the same Homebrew SDK.

1. Use a clean shell without credentials. Follow Quick start in a fresh checkout. Leave `OPENSSL_PREFIX` unset for discovery. Check `git diff --exit-code HEAD -- package.lock` after fetch and build.
2. Run each preview twice. In a 120×40 xterm-256color PTY type `K14type` after paint, check the draft with echo off, paste `東京 🩸` and edit. In the 980×720 window check the draft before and after resize and type again. Clear the draft. In `/settings` save a disposable skill directory with Ctrl-S, quit and check the setting on return. Window captures and PTY bytes don't measure physical input latency.
3. With port 1455 reserved for this checkout, run the following separate offline checks. Use `--run-only` only on unchanged inputs. Stop on the first failure. Never start the interactive binary directly.

~~~sh
./dev ui trust --frontend both
for group in review run stop-review queue isolated daily; do
    ./dev ui --run-only "$group" --frontend both || break
done
./dev ui --run-only stream --events 4096 --frontend both
./dev ui --run-only unicode --frontend desktop
./dev ui --run-only --idle 5
python3 -B scripts/check-seatbelt.py "$PWD/dist/magi-code-blood"
python3 -B scripts/check-seatbelt.py "$PWD/dist/magi-code-blood-desktop"
./dev native https test_recovery_private_files
for test in recovery_legacy recovery_unsafe_locks trusted reject wrong_identity expired unavailable redirect; do
    ./dev native --run-only https "test_$test" || break
done
~~~

The guarded journeys cover Direct edits, Stop during work and pending review, recovery and idle wake. The [lock tests](secure-transport.md#credential-continuity-and-recovery) used disposable files on APFS (umask 022), not a historical executable. Refresh, login and logout narrowed the empty 0644 lock in place to 0600. A blocked writer left it unchanged until retry. Unsafe shapes failed without credential traffic. Keep [device tests](https://github.com/magimetal/magi-code-blood/issues/52) and [live verification](https://github.com/magimetal/magi-code-blood/issues/32) separate.

### Linux local-only diagnostic

Start with Git, CA certificates, Clang and the [Linux arm64 compiler archive](https://github.com/anomalyco/blood/releases/tag/v0.0.25). Use the raw Quick start commands from `blood --version` onwards, **not** `./dev`, which selects the Apple wrapper. First run:

~~~sh
unset BLOOD_CC BLOOD_TOOLCHAIN OPENSSL_PREFIX
export BLOOD_TOOLCHAIN_AUTO=0
~~~

In this two-CPU VM with 1.9 GiB and no swap, the kernel killed `blood check` (137). Repeat on a larger host. On the baseline, both independent builds succeeded with Ubuntu Clang 18.1.3. The terminal worked without an OpenSSL SDK. The desktop executable reported missing Wayland/XCB/xkbcommon headers, then a missing renderer after a fresh build with the development packages.

For the window probe we followed [Blood UI's Linux instructions](https://github.com/anomalyco/blood/blob/v0.0.25/pkg/ui/README.md). We used Clang 19, Wayland, XCB/RandR, xkbcommon, FreeType, HarfBuzz and Fontconfig development packages, Mesa Vulkan and [wgpu-native v29.0.1.1](https://github.com/gfx-rs/wgpu-native/releases/tag/v29.0.1.1). Blood refused external package headers under `/opt/wgpu`. Installing `include/webgpu` and `lib/libwgpu_native.so` under `/usr/local` **inside the disposable container** worked. Set `BLOOD_CC` to an executable wrapper containing the following and use a fresh build slot for the desktop:

~~~sh
#!/bin/sh
exec clang-19 -DUI_LINUX_HAS_WGPU=1 -I/usr/local/include -L/usr/local/lib -Wl,-rpath,/usr/local/lib "$@"
~~~

For example, save the wrapper as `wgpu-cc` in a trusted checkout. After fetching:

~~~sh
chmod +x wgpu-cc
mkdir -p dist
BLOOD_CC="$PWD/wgpu-cc" blood --slot installed build magi.desktop.main --release --frozen -o dist/magi-code-blood-desktop
~~~

Use an X session with a window manager. The test used Xvfb and Openbox. Verify that Backspace clears the draft before entering commands. Synthetic Ctrl-C didn't reliably clear it. Neither a virtual display nor a local draft proves support for coding turns.

## M8 platform checks

Fresh checkout at db5cf56 on an existing development Mac, not a clean machine. Apple command line tools, Blood 0.0.22, Python 3, Homebrew and OpenSSL 4.1.1 were already installed. No system trust changes. A second host was not available.

| Platform | Terminal | Desktop | Transport | Isolated |
| --- | --- | --- | --- | --- |
| macOS 27.0.1 arm64 | Release built, signed-out PTY and guarded turns exercised | Release built, signed-out startup, headless turns and wake exercised | OpenSSL 4.1.1, system roots ready, verified private HTTPS | Native probes passed; nested sandbox_apply refused (71), no fallback |
| Intel macOS, Linux, Windows | Untested | Untested | Untested; fallback C test does not prove app support | Untested |

In both guarded adapters, project 東京 remembered Workspace after restart. Two file changes needed no decisions. One shell request needed one decision. A different directory still asked before editing. Native desktop startup was a process smoke test, not a visual check.

For [physical QA #52](https://github.com/magimetal/magi-code-blood/issues/52), use the guarded window procedure above with a human present. Record revision, OS, terminal, devices and scaling. Check held keys across Inspect and Allow, grant/revoke, Escape, Stop, Unicode paste and composition, drag-out, focus changes, resize and recovery. Verify final bytes and journal. Do not substitute headless events for physical input or [live account checks #32](https://github.com/magimetal/magi-code-blood/issues/32).
