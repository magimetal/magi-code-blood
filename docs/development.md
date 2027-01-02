# Development

Read [the architecture](architecture.md) first. Its rules decide where code belongs.

## Commands

Run `./dev help` from the repository root. Help and `./dev ui --list` need only Python 3 on the development Mac. Follow [Quick start](../README.md#quick-start) once per checkout through `blood pkg fetch`. Check `git diff --exit-code HEAD -- package.lock`. The wrapper disables automatic toolchain downloads and sets `BLOOD_CC` to the repository's OpenSSL wrapper. It respects `OPENSSL_PREFIX`.

Blood keeps workspace stores and packages in the user cache by default. Use a separate `BLOOD_DB` for each version when comparing builds. Blood 0.0.30 no longer auto-selects older checkout pins; for a trusted 0.0.29 checkout, explicitly set `BLOOD_TOOLCHAIN=0.0.29`. After switching toolchains, fetch the committed lock with `blood pkg fetch` rather than updating it. Keep the check before a frozen build: `--frozen` requires locked, offline inputs but still allows cache writes.

Reproduce one problem first. For a session picker regression:

~~~sh
./dev test packages/app/engine.blood -k 'an empty model'
./dev ui --list
./dev ui selection --frontend both
./dev quick
~~~

`./dev test` forwards arguments to `blood test` with normal caching. Try a file without `-k`, a workspace package such as `packages/app`, `--list` to inspect the selection or `./dev test --failed` after a fix. A non-test file selects sibling tests and one-hop callers. Blood 0.0.30 scopes direct package and test-suite targets to their dependency closure. Widen with `--all-reaching` for shared behavior. A name that matches nothing exits 2.

| Change | While editing | Before pushing |
| --- | --- | --- |
| Documentation only | Check links and changed examples | `python3 -B scripts/check-markdown.py` and diff checks, no routine builds |
| Package | File or name filter, rerun failures | Quick, wider reach and affected examples |
| Native or provider | Filter the offline suite | Quick, affected regression and release smoke |
| Shared UI or sessions | Pick a group with its restarts | Quick and affected groups on both adapters |
| One adapter | Select its frontend | Quick and smoke the affected release |
| Tooling, workflow or broad refactor | Exercise changed commands and failures | Quick, targeted integration and compare coverage in CI |

To check desktop input routing, run `./dev test packages/desktop -k 'pointer motion over details'`. After the headless window settles, the test counts `BeginDraw` marks during 20 separate pointer moves over a disclosure. It then clicks and commits 界 to the draft. On Blood 0.0.26 the five unfiltered registrations produced 41 draw calls during motion. Filtering for key, text, composition and wheel produced none. These counts measure callback entries, not frame rate or physical input latency.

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

### Claude subscription fixtures

The Claude subscription route is unavailable until the separate live check
in [#32](https://github.com/magimetal/magi-code-blood/issues/32) is approved
and passes. Only the private interactive launcher can compose these journeys.
The tracked release-fence tests are in
[claude_release_tests.blood](../packages/app/claude_release_tests.blood).
A separate local check used a hashed inert dial witness. That witness is not
in the repository and does not implement a model.

The protocol fake runs at a trusted absolute path in a disposable project.
The launcher filters both child environments by name. It removes API-key
and alternate-backend overrides, custom endpoints and headers, and proxy
variables. The bypass list names only loopback. The parent sends the relay
base URL over the generation launcher's stdin pipe, then closes the pipe.
The launcher has distinct probe and generation modes. It registers the
generation process group before reading to EOF, and refuses invalid or
missing records before exec. The base URL is in the fake CLI environment,
not its arguments. A process running as the same user can still read it.
The launcher does not change the parent environment or read CLI settings
files. The code checks setup-token presence by name, not value.
The journeys use synthetic stored accounts only. Authorization is
request-scoped. Do not log it or include it in fixture receipts.

The relay claims one nonce-bound IPv4 loopback request per generation. The
nonce does not identify the calling process or protect against same-user
inspection. At most eight pending request heads are read by the accept loop.
Each peer has a 32 KiB head limit and a 15-second deadline from accept, also
bounded by the overall deadline. The pending set buffers at most 256 KiB of
wire bytes, not counting allocations or kernel buffers. The accept loop reads
up to 4 KiB from each pending peer per pass. After scanning the whole set, it
may replace the oldest incomplete peer with a new one. Only the admitted
request starts an exchange worker. This does not guarantee access under sustained local
connection churn. The test network layer maps the relay's ephemeral bind to the
next free port in the driver's exact pool and permits connections only to
the two fixture upstreams. The process guard allows those upstream ports
and the exact relay pool, never the login callback. The fixture verifies HTTPS
with a throwaway CA. The driver tests denial against its own separate listener.

The relay caps heads at 32 KiB, requests at 8 MiB, responses at 16 MiB and
lines at 1 MiB. These are wire limits, not heap bounds. It retries typed
transient failures only before response headers, at most twice with waits of
1 s and 2 s. The retry journey observes the pre-header reset, not entry into
backoff. Its control lets the identical request retry without Stop. Private
inputs can contain instructions, not headers or credentials. The Messages
codec and MCP core need no capabilities. MCP stdio adds only Stdio. None of
this enables the route in a shipping app. See [Claude fixture input](context.md#claude-subscription-fixture-input)
for the local token estimate and its separate ceilings.

Run the driver assertion check without either adapter. To exercise the exec
wrapper with a fake CLI and no network, build the private fixture and run
the bootstrap check:

~~~sh
python3 -I -B scripts/check-claude-journeys.py --self-check
./dev build interactive
# Use Python 3.13 or later on macOS (the check uses os.waitid).
python3 -I -B scripts/check-claude-bootstrap.py
~~~

The runtime driver needs a private interactive build, an empty disposable
root and separate authorization for each frontend. It runs the Terminal
adapter in a PTY and the Desktop adapter with a headless feed. No window,
capture, real CLI or live provider traffic is part of these runs.

#### Account changes and the #32 check

Same-process Claude re-enrollment is not proved. The fixture creates one
admission per Engine. `serve_claude_fixture` pins it to one readiness account
and epoch. A failed recheck sets `Gate.claude_retired`. The normal `/new` path
creates a desk from saved settings. It neither probes for a new account nor
resets the retired fixture authority.

In both offline adapters, an account change blocked the old send or pending
edit. In the same process, `/new` left Claude unavailable. It started no fake
CLI generation, sent no request, and did not change the billing route. The
unsent prompt was recoverable with `/restore`. Restarting in the same project
and app state left the old journal intact. The new account's first request
contained only the explicit fresh prompt, with no old history, signed thinking,
usage, consent or queued text.

The account-loss message now asks the user to restart the app and start a
fresh session. Unsent drafts remain in memory. Use `/restore` and copy any
text you want to keep before quitting. Restart does not send it.

The unshipped interactive target also has a separate `claude-live` composition
for #32. It requires an explicit Claude route in disposable app state, an
absolute installed CLI path and a shared run directory. The fixed model and
effort are `claude-sonnet-5` and `high`. The app uses the existing Claude Code
sign-in, requires first-party subscription status, and forwards to the fixed
Anthropic Messages endpoint through the verified connector with system PEM
roots. The billing label describes sign-in, not charges. This entry point is
not part of either release app.

Both adapters and the probe share one budget: six Messages attempts and 42
status invocations. Empty directories reserve attempts before the POST or
probe starts; do not remove them during a run. A reserved attempt can fail
before sending. This mode does not retry an upstream failure. The fixture
driver's `rehearsal` case checks the same accounting with a fake CLI and the
loopback upstream. This is not evidence of live compatibility or billing.

Do not change the CLI sign-in during a run. If the account changes after the
last check and before the CLI sends, the app refuses the reply, but the
request has already been sent. The app checks saved permissions and execution
after the pre-send sign-in check and before it starts the turn. A change
after that check can still race with turn startup. Direct edits and writes that replace an
existing file check authority after staging recovery data. They then
revalidate the target before the first content write. An external authority change can still land between
that check and the write; neither the file lock nor Stop makes that interval
atomic. Isolated edits still check authority before dispatch to the worker. Do not start the internal worker arguments
by hand. A manual worker start runs the status command without the counter
and emits raw output. The apps and the probe count the call and do not emit
that output.

### Full reproduction and diagnosis

Skip the full local baseline. GitHub runs [three independent macOS jobs](../.github/workflows/ci.yml): Blood and consumers, native and release apps, and interactive verification. Report the exact PR head, what passed locally, the run link and pending results. Do not poll. Before merge, verify all three workers and **Blood checks** on the current merge candidate.

For diagnosis on a supported Mac, `./dev full` fetches dependencies and runs the same stages serially. It reports HEAD and local edits. Package verification and the standalone consumers read committed files instead of the working tree. For just the fresh optimized tests use `BLOOD_NO_VERDICT_CACHE=1 blood test packages --release --guard`. Report refusals separately and use the VM instructions below. The following sections include raw commands for individual checks.

## Where a change belongs

| Change | Place |
| --- | --- |
| Slash command | `packages/app/command.blood`, then `engine.blood` or `scene.blood` |
| Key that both apps use | `Stage.press` in `packages/app/stage.blood` |
| Function for scripts | `packages/tools`, with its line in `TOOL_DESCRIPTION` |
| Saved event | `packages/core/event.blood`; old session files must still load |
| Look of one app | `packages/tui` or `packages/desktop` |

### Reusable package ownership

The table tracks each library's source and direct consumers, including test harnesses. Five libraries are external Git dependencies pinned in [package.lock](../package.lock); `openai_compat` and `anthropic_messages` are in-tree members.

| Library | Current canonical repository and source | App integration | App pin source and direct consumers | Focused checks from the app root |
| --- | --- | --- | --- | --- |
| skillmd (Skill metadata and discovery) | `magimetal/blood-skillmd`: [README.md](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/README.md) | [skills.blood](../packages/app/skills.blood) chooses roots, applies preferences and builds the prompt catalog. skillmd parses metadata and discovers skills. | Git at repository root: full commit, pinned in [packages/app/package.blood](../packages/app/package.blood) and [package.lock](../package.lock) | `./dev test packages/app/skills_tests.blood`; library tests run in [blood-skillmd CI](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/.github/workflows/ci.yml). |
| gore (Blood) | `magimetal/blood-gore`: [README.md](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/README.md) | The [shared scene](../packages/app/scene.blood) owns the pool. The [terminal](../packages/tui/blood.blood) draws the canvas and the [desktop](../packages/desktop/main.blood) uses the wall. Magi owns scheduling, branding, layout and quiet behavior. | Git at repository root: full commit, pinned in [app](../packages/app/package.blood), [tui](../packages/tui/package.blood), [desktop](../packages/desktop/package.blood) and [package.lock](../package.lock) | `./dev test packages/app/scene.blood packages/tui/blood.blood packages/tui/screen.blood packages/tui/frontend_tests.blood packages/desktop`; library tests run in [blood-gore CI](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/.github/workflows/ci.yml). |
| proctail (Command capture) | `magimetal/blood-proctail`: [README.md](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/README.md) | [bash.blood](../packages/tools/bash.blood) uses proctail for process ownership and bounded output. Magi's tools own shell policy, permissions, deadlines, launcher readiness and result presentation. | Git at repository root: full commit, pinned in [packages/tools/package.blood](../packages/tools/package.blood) and [package.lock](../package.lock) | `./dev test packages/tools/bash.blood packages/tools/bash_tests.blood packages/tools/executor_tests.blood`, `./dev native integrity test_pipe_` and `./dev native --run-only integrity test_isolation_`; library tests run in [blood-proctail CI](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/.github/workflows/ci.yml). |
| codemode | `magimetal/blood-codemode`: [packages/codemode/README.md](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/packages/codemode/README.md) | [code_mode.blood](../packages/tools/code_mode.blood) runs scripts through codemode. Magi owns the host functions, approvals and policy. | Git at `packages/codemode`: full commit, pinned in [tools](../packages/tools/package.blood), [native tests](../tests/native/package.blood) and [package.lock](../package.lock). [workspace.blood](../workspace.blood) grants only `.Clock` to the [`ps` sibling](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/VENDOR.md) at the same commit. | `./dev test packages/tools`, `./dev native integrity test_script` and `./dev ui prompt`; both library packages are tested in [blood-codemode CI](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/.github/workflows/ci.yml). |
| codex (Model request or reply) | `magimetal/blood-codex`: [README.md](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md) | [model.blood](../packages/app/model.blood) and [setup.blood](../packages/app/setup.blood) connect the app to the provider client. [engine.blood](../packages/app/engine.blood) checks sign-in state and installs the verified transport. The [terminal](../packages/tui_main/main.blood) and [desktop](../packages/desktop_main/main.blood) launchers supply `codex.Secure`. | Git at repository root: full commit, pinned in [app](../packages/app/package.blood), [terminal launcher](../packages/tui_main/package.blood), [desktop launcher](../packages/desktop_main/package.blood), [native tests](../tests/native/package.blood), [interactive tests](../tests/interactive/package.blood) and [package.lock](../package.lock) | `./dev test packages/app`, `./dev native https test_trusted` and `./dev packages verify` (pinned OpenSSL probes). See [account continuity checks](#account-continuity-checks) and [blood-codex CI](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/.github/workflows/ci.yml). |
| anthropic_messages (Messages) | `magi-code-blood`: [packages/anthropic_messages](../packages/anthropic_messages) | The offline Claude fixture uses the codec to build requests and decode stream events. The app owns transport, account checks and tool dispatch. | In-tree, consumed by [app](../packages/app/package.blood); no dependencies, capabilities or FFI. | `./dev test packages/anthropic_messages`; `./dev packages verify`. |
| openai_compat (Chat Completions) | `magi-code-blood`: [packages/openai_compat](../packages/openai_compat) | The app owns endpoint policy, transport, key lookup and projection. | In-tree, consumed by [app](../packages/app/package.blood); no capabilities or FFI. | `./dev test packages/openai_compat`; `./dev packages verify`. |

[#120](https://github.com/magimetal/magi-code-blood/issues/120) tracks the five extractions. Update the ownership row, consumer manifests, lock entry and test links when a pin changes.

## Cross-repository work

For app-only work, start magi-code at the app checkout's root as usual. Run the app checks there. No sibling checkout is needed.

For a change that spans repositories, use a dedicated parent such as `magi-blood-dev/`. Keep only the app checkout and the package checkouts needed for the task there. Leave the parent outside any Git checkout and give each child its own Git history. Use real directories rather than symlinks. Put the app binary and application data outside the dedicated parent. Do not launch from your general development directory.

Example layout for work after the skillmd split:

~~~text
magi-blood-dev/
  AGENTS.md
  magi-code-blood/
  blood-skillmd/
~~~

Use a short `AGENTS.md` in the parent. Adapt the names to the checkouts for this task:

~~~markdown
# Coordinated app and package work

- The app is in magi-code-blood/. The affected package is in blood-skillmd/.
- Read AGENTS.md in both checkouts before making changes.
- Run each command in the checkout it targets. Report each Git diff separately.
- If a checkout is absent, report the missing path and stop that part of the task.
- Ask for review of edits and shell commands. Do not change permissions or fetch a checkout on your own.
~~~

Start a new session from the dedicated parent. The app loads `AGENTS.md` from the session directory. It does not walk up to a parent or load guides from the child repositories. Ask the agent to read each affected checkout's `AGENTS.md` as a file before editing. A guide supplies instructions, not permissions.

Check the directory and effective permissions before submitting the task. With the default Direct + Supervised settings, ordinary reads under the parent are allowed. Edits and shell commands ask. Paths outside the parent are still denied by the file tools. The parent is one permission scope: the app checkout's project settings do not carry over. An approved Direct shell command runs with host privileges. Review its complete command and do not use it to bypass a file refusal. See [Permissions](usage.md#permissions).

Run Git with `git -C magi-code-blood diff` or `git -C blood-skillmd diff` from the parent. For a test, change into the intended checkout for that command. For example, use `(cd magi-code-blood && ./dev test packages/app/skills_tests.blood)` from the parent. Changing the shell's directory for a command does not move the session or change its permissions.

### From a bug to a reviewed pin

1. Reproduce the failure in the app as it builds from its committed inputs. Use the ownership map to separate library behavior from app policy. If both changes belong in this repo, use the usual app branch. If a library has moved, check the sibling's repository and revision before starting. Keep a separate branch and review history for each affected repository.
2. Add a focused regression in the owning package and test the fix there. Test the app against that exact candidate in a disposable copy of the app workspace. Record the revision and whether local edits were included. Run affected app tests and exercise both front ends where behavior is shared. Keep the compiler pin and OpenSSL wrapper. Never edit the dependency cache or turn the normal checkout into a local-path build.
3. Review the package change in its own repository. Follow the release standard in #120. Keep the public API, package name, source provenance, license and notices intact for an extraction. Release the reviewed commit under a versioned tag with notes. Verify the install and example from a fresh independent consumer against the published commit, without sibling checkouts or local URL remaps. A local candidate check does not prove the public install.
4. In a linked app PR, pin the same full reviewed Git commit in every direct consumer and commit the regenerated `package.lock`. Check source URL, package path, commit, and any capability or FFI changes. Keep moving refs, local paths, submodules and vendored copies of the extracted library out of the app build. On first extraction, remove the in-tree implementation in the verified switch and update its ownership row, catalog and standalone checks.
5. From the committed app candidate, verify the lock, standalone consumers, affected app checks and frozen builds without sibling sources. Link the package release and commit, app PR, independent consumer result and rollback. For a rollback, restore the previous working dependency declarations and matching lock together. For a first extraction, also restore the in-tree package and the matching docs and checks. Rerun the same checks without moving or deleting the published tag.

For an incompatible change, keep the app on the last compatible pin until its migration is ready. Prefer a compatible transition release when possible. Otherwise document the break in the package release and test the app migration against the candidate before review. Land the app migration, all consumer pins and the lock together. Include the app-side API or settings changes in the rollback if they depend on the new version.

### Tooling handoff

Use the package commands when working across repositories. The ordinary app build reads only its own workspace and lock; it never looks for a sibling checkout.

| Command | What it does |
| --- | --- |
| `./dev packages [--workspace DIR]` | Reports ownership, app pins and local status without contacting remotes. An in-tree library has no Git pin. Paths with Git filters (such as Git LFS) can appear dirty, and edits inside submodules are not reported. |
| `./dev packages --workspace DIR checkout NAME` | Clones a missing external library into the dedicated parent. It reuses a matching checkout at its current revision, even if detached or dirty. It does not fetch into an existing checkout. |
| `./dev packages [--workspace DIR] test NAME [--dirty]` | Tests the package, then tests the app and builds the terminal and desktop in a disposable copy. It does not launch either app or replace a release executable. |
| `./dev packages verify` | Checks pins and grants from committed HEAD and runs the distribution checker. It needs no sibling checkout. |
| `./dev packages update NAME REV [--apply]` | Previews a revision and lock diff. To apply it, pass the full commit from the preview and `--apply`. The command leaves changes unstaged. |

Pass `--workspace` before the subcommand. It names the non-Git parent of the app and package checkouts. A relative path starts in the directory where you invoked the driver, not where the driver runs Blood. From the dedicated parent, use `./magi-code-blood/dev packages --workspace .`. The driver does not repair a missing or wrong origin. The five external libraries have Git pins; `openai_compat` and `anthropic_messages` are in-tree members. For Codex, the sibling checkout is `blood-codex`.

Candidate tests use the checked-out revision, including detached HEAD. They refuse dirty candidates unless you pass `--dirty`. That includes tracked edits and unignored new files from the candidate. The app copy includes tracked working edits so you can test an app adaptation; add new app files to the index first. Build inputs retain the app's compiler pin and OpenSSL wrapper. External candidates, including Code Mode's `ps` sibling, resolve at the same commit from a temporary Git source. A dirty external candidate gets a disposable commit, printed alongside its base revision. Use a `TMPDIR` without spaces or special characters for the local Git URLs. The app and sibling checkout paths may contain spaces.

For a first extraction, `./dev packages test NAME` selects the in-tree member while the inventory still lists `member`. It cannot select an external candidate yet. Push an initial library commit to the canonical HTTPS repository for the disposable app to pin; the candidate commit can stay local. In a disposable app checkout, remove the in-tree copy, pin that initial commit, update the inventory, regenerate the lock, and commit those changes. Then run the candidate test with the library checkout under the same dedicated parent. The [skillmd pilot](https://github.com/magimetal/magi-code-blood/issues/124) used this workaround. A candidate test does not verify the final app switch or the public install.

The disposable copy is not a sandbox. Candidate code runs with your real `HOME`, any credentials in your environment, and your account's full access. The driver replaces only the application's home (`MAGI_CODE_BLOOD_HOME`). Review the candidate code before running `test` or `update`.

Preview a full commit or an explicit tag such as `refs/tags/<tag>`. Preview and apply use the canonical upstream, not the sibling checkout. The driver rewrites pins in every direct consumer, regenerates the lock and reports capability, FFI and callback changes. Update the pinned links in the README, architecture and ownership docs before committing the pin change. It does not widen grants or move unrelated lock entries. If a release needs those changes, review them separately. Both preview and apply check the app from committed HEAD. An uncommitted app migration can make the check fail before the driver shows a patch. Commit the app changes and any pending pin input edits before running an update. A repeated apply of the same full pin is a no-op. To roll back a committed update, apply the previous full commit or revert the app pin commit. Review the diff and run the checks from [the pin walkthrough](#from-a-bug-to-a-reviewed-pin). Publishing, tagging, pushing and merging are separate actions.

[The package inventory](../scripts/package-owners.json) records where each library lives. The driver reads pins and consumers from the workspace, manifests and lock. In each extraction PR, replace the inventory's `member` with the verified HTTPS `url`, repository-relative `path` (omit for the root), and sibling directory `checkout`. Update any `siblings` paths, the ownership table and the [README catalog](../README.md#reusable-blood-packages) in the same PR. Link directly to the library README at the full commit from `package.lock`, not at a tag or branch. For example, use the URL shape `https://github.com/OWNER/REPO/blob/COMMIT/path/README.md`. Run `python3 -B scripts/check-package-ownership.py` to compare the inventory names and source locations with the table. The app Blood worker runs this check.

### Library CI and release checklist

Use this checklist in each library repository before removing its source from the app. The library's [app integration and focused tests](#reusable-package-ownership) stay in the app. Library unit tests move with the library.

- [ ] Pin the supported compiler in `package.blood` or `workspace.blood` and the demo. Install the same version in CI. Keep the package license, notices, author credit and vendored licenses (including PsychoScript for Code Mode).
- [ ] Declare only needed capabilities, FFI and callbacks. Run `blood pkg lock` if dependencies changed, commit the lock, then run `blood pkg fetch`, `blood check --frozen` and `blood lint`. Fail CI if the committed lock changes. Test package and demo without the app checkout or other unpublished dependencies.
- [ ] In `.github/workflows/ci.yml`, run `blood test <library-path>` and, where supported, `BLOOD_NO_VERDICT_CACHE=1 blood test <library-path> --release --guard`. Report skipped or refused tests and run VM-only cases separately. The library workflow runs on library changes, not every app edit. Link the green run for the exact revision in the migration or pin PR; the app checker verifies the pinned workflow exists, not its result.
- [ ] Before releasing, use a separate empty project to build and run the README example from a disposable Git copy of the candidate. Substitute only that copy's `file://` URL and full SHA, including any sibling grant URL. Set `BLOOD_PKG_ALLOW_LOCAL=1` only for that check. As a negative control, add a source-free `Dep { name: "magi.app" }` to the disposable consumer and require `blood pkg lock` to fail for the missing app package. Remove the dependency and verify the example succeeds again. For local app integration, use `./dev packages test NAME` while the library is a workspace member. To test an external candidate before the first switch, use the disposable app commit described in [Tooling handoff](#tooling-handoff). Once the app has a Git pin, use `./dev packages --workspace DIR test NAME` with both checkouts under `DIR`. Neither check verifies a public install.
- [ ] Release the reviewed commit under a versioned tag with notes covering the compiler, grants and compatibility. Then copy the documented Install and Example blocks into a **new** empty project outside the app and library checkouts. Use the canonical HTTPS URL and published full commit. Use a fresh `BLOOD_PKG_CACHE` and no sibling checkout, app files, local-path allowance or Git URL rewrites. Run `blood pkg lock`, inspect the locked URL, path, commit and grants, then run `blood check` and `blood run --release --frozen`. Keep provider traffic and accounts synthetic. Link the result and tag in the app pin PR.

[Codex CI](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/.github/workflows/ci.yml) compiles the [readiness](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/tests/secure-readiness.c) and [unavailable-backend](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/tests/secure-unavailable.c) probes against its root `secure.c`. It tests the unavailable stub, installed OpenSSL, missing roots, missing and incompatible dylibs, and verified TLS with a private socket pair. The app Blood worker runs that same probe suite from the pinned source via `./dev packages verify`. The app keeps its own [compiler wrapper](../scripts/openssl-cc) for builds; the native and interactive workers still test app/provider integration offline.

[#123](https://github.com/magimetal/magi-code-blood/issues/123) verified mixed and fully external forms with disposable Git fixtures, not published installs. [#124](https://github.com/magimetal/magi-code-blood/issues/124) verified the first public install with [skillmd v0.1.0](https://github.com/magimetal/blood-skillmd/releases/tag/v0.1.0). [#125](https://github.com/magimetal/magi-code-blood/issues/125) verified [gore v0.1.0](https://github.com/magimetal/blood-gore/releases/tag/v0.1.0) in a fresh independent consumer from the public repository root. [#126](https://github.com/magimetal/magi-code-blood/issues/126) verified [proctail v0.1.0](https://github.com/magimetal/blood-proctail/releases/tag/v0.1.0) the same way. [#127](https://github.com/magimetal/magi-code-blood/issues/127) verified [blood-codemode v0.1.0](https://github.com/magimetal/blood-codemode/releases/tag/v0.1.0) in a fresh independent consumer with the `ps` sibling at the same commit. [#128](https://github.com/magimetal/magi-code-blood/issues/128) verified [blood-codex v0.1.0](https://github.com/magimetal/blood-codex/releases/tag/v0.1.0) in a fresh independent consumer with its own compiler wrapper, explicit FFI and the four HTTP grants.

### Walkthrough contract

Use disposable Git repositories and separate throwaway `HOME` and `MAGI_CODE_BLOOD_HOME` for app checks. Keep Direct + Supervised, with no remembered grants or permission changes. A small text fixture is enough to check boundaries before testing real package code:

1. In the app checkout, ask for a display-copy change. Expect the app guide to load, only the app file to change after approval, and one app diff. Deny the first edit review and verify that the original bytes stay unchanged. A shell diff still needs approval.
2. In the dedicated parent, ask for a fixture library behavior change and a matching app text change. Expect only the parent guide to load automatically. Verify that the agent explicitly reads both repository guides, identifies which file belongs to each checkout and requests approval for each edit. Expect two separate diffs. Launching instead from the app child leaves the package outside the file boundary.
3. Repeat from a parent without the required package checkout. Expect a missing directory in Git or a refusal when reading its guide with the file tool. Report the missing checkout before editing the app. Do not substitute another checkout, clone, or request more permissions to continue.

Offline checks can verify instruction loading, file refusals, injected review decisions and per-checkout diffs. They do not show that a live agent reads and follows the guides or handles interactive approval correctly. Record those results separately.

## Capabilities

Each `package.blood` lists what its code may reach, such as files or the network. Keep these lists short. Explain a new capability or native function in the change that adds it.

## Check packages before sharing

Keep the [reusable package table](../README.md#reusable-blood-packages), [package inventory](../scripts/package-owners.json) and READMEs in sync. A workspace row links to its local README. An external row links to the README at the app's locked commit in the owning repository.

1. Check `blood guide packages` and existing first-party libraries. Keep app policy and `magi.*` dependencies out. Declare capabilities, dependencies and any native symbols in `package.blood`.
2. Mark exports and their fields `pub`. Use `priv` for new implementation details. For `gore`, run `blood map --sig 'gore.*'`, `blood show --sig gore.Wall` and `blood show --callers gore.Wall.paint` in the library checkout and compare with the previous revision. Leave layer operation visibility to the service declaration; do not write `pub` or `priv` on the implementation. Check external consumers too. Document migration separately before removing access.
3. Follow the [released gore README](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/README.md). Under `## Install` and `## Example`, put the manifest and offline main in fenced `blood` blocks. Use the canonical Git URL, `rev: "FULL_COMMIT_SHA"` and the package path (omit at the repository root). Explain versions, grants, opt-ins and limits. Return nonzero if the example fails.
4. Include the package license and attribution. Add the README link to the root package table, update the [license table](../README.md#license) and mark the package reusable in [architecture](architecture.md#packages). Commit before testing.

Run `./dev test packages/tools/bash.blood packages/tools/bash_tests.blood packages/tools/executor_tests.blood` for app command capture. The [proctail library](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/README.md) tests bounded capture and process group teardown in its own repository. Run `./dev native integrity test_pipe_` for Direct and `./dev native --run-only integrity test_isolation_` on the same build for Seatbelt. Check Stop-to-ready and process disappearance separately, before fixture teardown.

Run `./dev test packages/app/skills_tests.blood` for app discovery, settings and policy. These tests check the exact prompt suffix and the separate discovery and prompt limits. The [skillmd library](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/README.md) tests parsing and discovery in its own repository. Use `./dev native integrity test_isolation_linked_context` to check the repository trust boundary.

Run `./dev packages verify` against committed HEAD. It checks the app's dependency fetch, frozen check and unchanged lock, then runs `sh scripts/check-package-distribution.sh HEAD`. Use that script directly to check the catalog and examples at another local commit. Both commands ignore working edits to package inputs.

The checker reads ownership, consumers and pins at the requested revision. It rejects missing, stale, duplicate or mismatched entries. For each external library it checks the package path, source, commit and matching grants for every direct consumer, including test manifests. Match the standalone example's minimal authority by target and source. Declare one grant per target in `workspace.blood`, not in member manifests. If the workspace already declares that target as a direct dependency, use the matching approval on its `Dep` instead of adding a grant. For Code Mode, the lock must resolve `ps` at the same commit, and the grant must name its Git URL and path without a separate revision.

Each example runs in its own project. The checker still supports in-tree packages (covered by fixtures): those examples use an exact local Git snapshot and do not prove public availability. For external pins, the checker reads the package README at the canonical HTTPS commit. For a nested package, it follows an explicit repository README link within that checkout only if the package README has neither an Install nor an Example heading. It runs the example in a fresh consumer without app sources, local remaps or a warm package cache. The app Blood worker runs this verification on every change. It keeps app unit tests, guarded tests, lint and app checks. It does not run the libraries' Blood test suites; for Codex it also runs the pinned OpenSSL probes. The native, interactive and aggregate **Blood checks** jobs still gate the app.

Run `python3 -B tests/test-package-distribution.py` to exercise in-tree, mixed and fully external layouts. The external tests map synthetic HTTPS origins to disposable Git repositories. They cover catalog, source, grant and sibling-lock drift, an example that tries to use the app, and isolation from a simulated Git caller. A local fixture pass does not prove a public install.

### Blood 0.0.30 migration

- Codex now preserves HTTP status for oversized refusals and can classify complete quota or rate codes in the bounded prefix. The app already uses Codex’s fixed messages and retry decisions. The loopback checks cover the cutoff, a held-open refusal and a truncated quota reply. No transport or permission changes.
- Gore changes spacing documentation only. Proctail adds drain and capacity coverage but keeps the capture API and behavior. Skillmd adds YAML front-matter tests. Code Mode adds regex and fixture cleanup coverage; the vendored PsychoScript is unchanged. The tokenizer changes its workspace and CI, not its code or vocabulary. None adds authority.
- The workspace and locked dependencies do not use `pkg/grammar` tag dispatch. Its new 65,536-state and 262,144-suffix limits do not require a migration here. The stricter ownership checks require no source changes.

### Package choices

- The app uses `ui.doc.LengthLimit.fit_prefix` to fit whole graphemes into the first 96 bytes of a context excerpt. Escape the result afterwards. Neither that display budget nor the editor’s caret position determines how much history the model receives. Keep byte tails in proctail and exact byte limits in tools.
- In the terminal, CR and encoded Enter submit a prompt. LF decodes as Ctrl-J. The shared multiline editor already handles it, Shift-Enter and Alt-Enter. Don’t translate pasted newlines into key presses. The desktop uses the same editor, not a native `ui.TextField`. Check decoded input and undo with `./dev test packages/tui/frontend_tests.blood packages/desktop/frontend_tests.blood`.
- Skill headers use YAML string views, not float conversion. Invalid headers, including unquoted values or comments with an embedded U+FEFF, are skipped. PsychoScript passes explicit Unicode script properties through to regex. The default for bare script names still includes script extensions. The patch is maintained in blood-codemode; see [the vendor notes](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/VENDOR.md).
- The [MCP packages](https://github.com/anomalyco/blood/tree/v0.0.30/pkg/mcp) could test a future protocol adapter in memory with `client` and `testing`, then carry messages over `http` or `process`. Skills, tasks and events describe remote operations. They don’t implement local ordered skill discovery, journal recovery or cancellation of an owned process group. The stdio runner is not Code Mode’s child protocol or a byte-tail collector. MCP OAuth discovery doesn’t replace Codex login, PKCE or token rotation. Keep [verified transport](secure-transport.md) at the client boundary.
- Keep Blood HTTP and the verified OpenSSL adapter: `tls.awslc` is not a drop-in implementation of streaming `http.Tls`. Replacing the transport with an OS-native HTTP client is a separate design, not a toolchain update; it would need to preserve destination checks, credential handling, deadlines and cancellation. See [alternatives](secure-transport.md#decision-and-compiled-feasibility).
- Keep proctail for bounded tails and group teardown: `std.sys.run_bytes` stops the producer on overflow. Neither it nor the MCP stdio runner replaces Code Mode’s bidirectional host protocol. Keep the in-tree Chat Completions codec and the vendored interpreter; no new first-party API replaces their contracts.
- For future image previews, check `image.crop` and `image.resample_region` before copying pixels. The font parser reads font tables, not shaped text or caret geometry. Keep the existing UI layout and the one-symbol worker wake service. `std.path.anchor_in` resolves paths lexically, not repository trust or symlink confinement.

### M15.5 integrated review

Compared b9ab743 through 1f2d5f32bf32eb3024f747e736ff09e66e502e6a (#109 through #113). Tested the ownership follow-up at **a498b8b6a4024a308db19edc42725d1e800abe85**. See [paired stream and idle results](frontend-measurements.md#m155-integrated-replay). No local blocker for #59. Require all three workers and Blood checks on the merge candidate.

Blood 0.0.26 (26b18274) verified 24 locked dependencies including magi_tokenizer 0.2.0 (bab9faf). No change to the lock, workspace grants, native sources or bindings. App now reaches YAML through skillmd (Fs, with Env for tests only). Tools grants proctail Clock, Process and Scheduler. Neither adds FFI. The OpenSSL wrapper supplied the Homebrew libssl path for runtime loading, not a link-time dependency. Both launchers retained DNS-SD.

- Compared normalized Blood signatures and struct fields with the baseline. All 99 declarations and 75 public fields of codex, codemode and gore remain. All five libraries mark exports explicitly and have no Magi dependencies. At that revision, codex, codemode and gore were Apache-2.0, PsychoScript was MIT, and the in-tree skillmd and proctail copies were AGPL-3.0-or-later. The checker regression passed. Each committed README installed, checked and ran from a separate local Git consumer. This checks the resolver, not public hosting or a clean machine.
- Quick passed 329 package tests (261 executed, 68 cached), check, lint and diffs. The fresh release guard selection passed all 13 Code Mode and tool tests. With both shipping entry points, dead-code lint reported ten definitions, including fixture probes and public library APIs. Adding integrity and interactive left zero dead and nine test-only definitions. Don't prune external entry points by launcher reachability.
- Built frozen tui, desktop, integrity and interactive. After builds, 57 serial integrity cases passed: 19 review, 21 isolation, 11 pipe and six script, cancellation and retry cases. One private HTTPS context/review control passed. In a separate boundary check, both Direct and Isolated returned the last line plus LF from 8,388,608 copies of `a\n` at exactly 16 MiB (offset 8,388,608, limit 2). The refusal fixture also checked invalid UTF-8 beyond the requested line and an oversized file.

**Where ownership matters.** In a disposable release test, sample per-thread `std.perf.heap_bytes()` around each call after building its input. On 1f2d5f3, passing a single 65,536-byte ASCII return value and no logs through `report` allocated 131,192 bytes. On a498b8b it allocated zero. At 1 MiB, including shortening, the same call went from 1,278,088 to 229,400 bytes. Passing 1 MiB of ASCII plus LF to `single_frame` went from 2,097,160 to zero. `Bytes.into_str` validates UTF-8 and transfers the allocation, including spare capacity. These counts exclude input creation, JSON decoding and child execution. They don't measure peak memory. Keep the reusable parent decoder on borrowed bytes. The edit path still needs the original for stale checks and rollback.

**Reuse decisions.** A build-log viewer can use proctail directly. `run_bytes` stops the producer on overflow. It can't replace the tail collector or the bidirectional file and script protocols. An editor can parse an unsaved skill with skillmd. Root trust, preference overrides, prompt limits, shell deadlines and the Seatbelt marker remain app or tools policy. Keep LF selection on `find_byte` views rather than allocating a vector of lines. Session recovery commits only newline-terminated records and reports damaged event positions. A generic log reader doesn't need that contract. Keep the short loop local and continue using Blood HTTP's SSE parser and diff's unified patch functions.

One upstream candidate: a shareable event post in `ui` for a build-log window receiving worker notifications. In a separate headless Blood project, calling `ui.WindowHost.post_event` inside a fork failed with `worker_violation`. A one-symbol shareable service like the desktop adapter's posted a numbered event that the owner polled and verified. The initial combined run hit a 50 s command timeout. A separate frozen build and four executions passed. Keep the narrow binding here until the host exposes that operation separately. Don't share the whole window service or publish a second UI package.

## Execution integrity

Run the native lane on Apple silicon macOS with Python 3, Blood 0.0.30 and [Homebrew OpenSSL](secure-transport.md). Leave loopback port 1455 free. No account or trust-store changes.

Use the Quick start compiler setting for Magi builds. For a standalone Codex consumer, use the wrapper from the [pinned Codex checkout](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md#install), not the app checkout. The other four standalone examples need no wrapper. The offline certificate fixture needs a recent OpenSSL CLI with both `x509 -not_before` and `-not_after`. It checks support before creating certificates. Neither app runs this command.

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
blood test packages/app
blood check
blood build integrity.main --release -o dist/integrity --frozen
python3 -B scripts/check-https.py -v -k account -k recovery -k concurrent_rotation -k speed_identity
python3 -B scripts/check-integrity.py -v -k refresh -k route_queued -k route_fresh_origin -k control_grant
blood build interactive.main --release -o dist/interactive --frozen
python3 -B scripts/check-interactive.py
```

Codex unit tests live in [blood-codex](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md). For the app's verified OpenSSL build, `test_unavailable` checks missing roots, refusal before any HTTP request, and recovery. The HTTPS fixture also checks pre-submit TLS failure, interrupted publication, a second writer, delayed approval, queue order and a stale history choice. Add `-k deadline` for the one-second turn and approval checks against a held writer. Use `-k recovery_legacy -k unsafe_locks` for descriptor migration and `-k delayed_logout -k account_idle` for replacement and idle status. The guarded adapters also observe a writer without submitting any commands. The plain fixture checks the combined send boundary. Both adapters exercise renewal, replacement, explicit continuation, Standard fallback and draft-preserving cancel. These are process and visibility tests, not live-account or power-loss tests.

## Execution controls verification

Run the native lane above with `-k control` to repeat writer, settings, grant, deadline and recovery tests. Use `-k control_cached` to compare the seventh shell dispatch, request count and saved results with and without an input cap. The fixture reports synthetic usage in small replies; it needs no account. Two independent Engine processes share disposable storage only when testing contention. Commands and acknowledgements on pipes form readiness barriers. See [platform boundaries](execution-controls.md).

macOS: after building release binaries, run the [Seatbelt checks and measurements](isolation.md#verification). The native CI lane probes the fixture and both real launchers. Missing backend is a test failure there. Keep app storage, HOME, skill roots and projects disposable. Do not sign in.

## Context verification

Blood 0.0.30 resolves one `magi_tokenizer` dependency from `packages/app`. Use `blood pkg fetch` in a clean checkout, then `blood check`. Add `--frozen` to the three release builds. Check `git diff --exit-code HEAD -- package.lock`. The [full Git revision](https://github.com/magimetal/magi-tokenizer/tree/3281bdba2a21580d37fbffaef1dbadf6e342efda/blood) pins 0.2.2 with Blood 0.0.30 support at path `blood`. Upstream CI owns vocabulary generation and six-encoding tests. App tests cover tokenizer contracts and planner parity. No separate tokenizer checkout or test target here.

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

For a manual foreground check, run `python3 -B scripts/check-interactive.py --window`. Verify the printed PID owns the fixture window before typing. Follow the prompts: `/model` with a trailing space, Return, wait for discovery, Esc, `go` and Return. Check the synthetic src proposal. Press Ctrl-R then Ctrl-Y separately for Inspect and for mutation. Close only that window after the harness confirms the edit. Do not sign in. If identity is unclear, interrupt the harness.

### Foreground approvals and Stop

Run one command at a time, in a fresh checkout at the agreed revision. Each builds the frozen test executable and starts a new guarded fixture with Direct execution and Read = Ask. Use only synthetic text. Do not sign in, run the executable yourself or reuse this state with a release app.

~~~sh
./dev ui --manual terminal
./dev ui --manual desktop
~~~

Use a dedicated foreground terminal with no redirection. Start at 120×40. Check that Ctrl-, opens Settings before starting the prompts, then press Esc. If the terminal cannot distinguish Ctrl-, from plain comma, report that limitation. The terminal adapter takes over that tty and receives resize notifications. For desktop, verify the window belongs to the **printed PID** before typing. Stop if the identity, path or command differs. Keep these instructions visible elsewhere. Wait for each proposal and for each turn to finish. Submit the prompt words exactly as shown. Allow once means Ctrl-R then Ctrl-Y or a fresh primary click.

1. Type `/model` followed by a space and Return. Wait for discovery. Press Esc.
2. Send `read`. Check the disposable `work/src` target. Try pressing Remember, dragging out and releasing. Try a focus change or resize while pressed. The review must stay open. Deliberately choose Remember (Ctrl-R then Ctrl-G). Open Settings with Ctrl-, or `/settings`, then F2. Check the one grant. Ctrl-X revokes it. Press Esc.
3. Send `again`. Require another read review. Allow once. Send `deny`. Allow Inspect once. Hold Ctrl-Y across the transition. The mutation must still need a decision. Release and press Esc to deny it.
4. Send `edit`. Approve Inspect and the `old` → `new` replacement separately. Check the proposal after each transition. Use fresh gestures or rearm for each decision.
5. Send `hold`. Review only `echo $$ > shell-pid; sleep 8; touch late` in the disposable project. Allow once. **While the command runs**, type `plan` without Return, open Settings with Ctrl-, then press Ctrl-C. Expect Stopped. Press Esc if needed. Check the draft and caret. Send that draft with a fresh Return. After the final reply, press Ctrl-C at the empty prompt to quit.

Allow six minutes through denial and four more to start the shell. Stop before the eight-second sleep finishes. After Stop, allow one minute to submit and another to quit. If the command finishes first, start a fresh run.

The harness checks seven reviews, grants 0 → 1 → 0, both read results, file bytes after denial and replacement, absence of `late` and the ordered journal. It checks the shell's process group as soon as Stopped appears, before waiting for the follow-up. The draft must be exactly `plan` with the caret at 4 in Settings, at Stop and back in the prompt. Correcting a lost draft or caret later does not count. The observer emits a fixed marker for the synthetic draft, never arbitrary typed text.

For the automated failure checks, run:

~~~sh
./dev build interactive
python3 -B tests/test-dev.py
python3 -B tests/test-foreground.py -v
~~~

The PTY test passes `--foreground-events` to the guarded terminal runner. It waits for both rendered text and fixed checkpoints on a separate pipe. In order: `catalog` means the fixture model arrived, `prompt` means the picker closed on an empty idle prompt, `submitted` confirms the first request contained the exact message `read`, and `review` confirms proposal 1. A timeout reports the last checkpoints and whether the text arrived. EOF fails immediately. The slow-reader case uses 13-byte reads and a nonblocking tty to exercise output backpressure without resending input.

The PTY tests interrupt the guarded runner during the first read review and again while Bash and its sleeper are live. They repeat with a stalled fixture to force termination after the one-second grace period. The fixture owns a private OS session. Bash creates another process group in that session. On teardown the runner checks kernel session membership before signaling any remaining group, even if the shell has been reparented. It never takes a signal target from the project PID file. Both groups must disappear before the command could finish naturally. The normal Stop check runs **before** teardown, so cleanup cannot turn a leak into a pass.

Keyboard input and capability replies still go directly to the fixture. The harness relays output through a PTY that mirrors the operator’s window size. It tracks the mode changes Blood actually sends, including Kitty keyboard pushes and DEC pixel mouse (1016), theme (2031) and grapheme (2027) reporting. On exit it undoes only changes still outstanding. The tests check termios and the control sequences with no replies and with simulated settable, already enabled and mixed modes. An existing mode must not be reset. Each Kitty push must have exactly one pop.

These checks do not identify physical input or prove that a gesture was intentional. Report any early decision even if the harness passes. The two foreground runs do not share a writer or session.

## Settings verification

Run `./dev ui trust` on both adapters. The linked cases share disposable state. They set the Workspace preset over a draft in one project, reach a real shell approval after two edits, restart, deny an edit in a different project, then return to the first project. A temporary Ask rule must disappear after removal. Cancelling the project reset must leave the saved bytes intact and the next edit automatic. The driver reserves NUL for F2 and DEL for Left on the headless desktop. These are fixture bytes, not user shortcuts.

Use `./dev ui --run-only grant` on the same build for pointer revocation, `combined` for budgets and speed, and `./dev native https test_speed_` for opposite save orders, restart and two writers. For local comparisons see the [Settings captures and physical checklist](settings-review.md). The terminal adapter receives clicks on press, so Settings checks the release against the same overlay and preview. Terminal grid changes cancel a press even if the overlay width stays the same. Desktop holds a Settings release and subsequent input in order until the end of that event batch. A resize or focus change invalidates the gesture before the click can save. Retest the grant coordinates and the desktop scene keys when changing layout.

Run `./dev test packages/desktop -k 'PR99 desktop routing'` to check input after a cancelled disclosure. The headless tests post the click, keys or wheel motion, text and resize before the next poll. Compare with no click and no resize. Scrolling keeps the prompt as the destination. A cancelled transition to Settings must not redirect edits to the prompt, but Ctrl-C must still cancel an active turn. Check the engine cancellation source, not just the draft or status line.

For the review regressions run `./dev test packages/app/editor_tests.blood packages/app/destination_tests.blood packages/tui/screen.blood packages/desktop/desktop_tests.blood -k 'PR97 '` on a host with the headless renderer, then `python3 -B tests/test-dev.py`. The Skills writer checks the editor's original directory list against the worker snapshot before the existing full-file comparison under lock.

To reproduce the nested release smoke, build `tui` and `integrity` from the same checkout and run `python3 -B scripts/probe-frontend.py --terminal "$PWD/dist/magi-code-blood" --processes 1 .`. A child failure names the probe and reports its last diagnostic. The PTY fixture names each wait separately, including repeated targets such as Confirm. A failed invocation is not a measurement.

## Transcript and result navigation

For the shared rows, input and panel tests run:

~~~sh
./dev test packages/app/activity_tests.blood packages/app/app_tests.blood packages/app/frontend_tests.blood packages/app/retention_tests.blood
./dev test packages/desktop packages/tui -k 'M15 '
./dev ui selective
./dev ui --run-only review
./dev ui --run-only queue
~~~

The selective fixture checks the second result, the end marker and a single Left after extra Rights on both adapters. Only the preview worker scans for the boundary. Keep the session and revision guards on every reply. Recheck the same request bodies and journal after inclusion, Undo and a fresh send. For the synthetic release sessions, screenshots and physical handoff see [Transcript review](transcript-review.md). Separate paint observations from physical input and repeat the closeout below after rendering changes.

## M14 closeout replay

For M15, start with `./dev ui stream`. Use the existing guarded prerequisites above. The [report](frontend-measurements.md#m14-closeout-after-pr-93) separates the daily task from its provider and approval waits. A failure or a missing sample invalidates the comparison. Do not set a CI speed threshold.

~~~sh
./dev ui stream
./dev ui --run-only daily
./dev ui --run-only phases
./dev ui --run-only pressure-exit
./dev ui --run-only --idle 5
~~~

Keep the binary current between commands. Stream uses the M14 seed below. Phases uses the daily mixed shell and three reads, one reviewed replacement and grep. It adds a transient error on the request containing the test result. The private handler waits for the visible marker on each attempt. It never needs a real credential. Confirm three complete turns (Done, Cancelled, Done), six accepted replies and seven Responses attempts. Run three times for the local series. Pressure-exit uses a complete finite response, closes with the pump paused and then reopens the same journal. Terminal loss is intentional only in this case.

Read the JSON rows together:

- In daily and phases, `queued_dispatch_ms` measures the driver write of after plus Return through the matching handler’s full body read. Both use Python monotonic time. Keep the Stop observation (step eight) and Blood admission (third enter_to_Admit in phases) separate.
- Daily steps are elapsed driver intervals. Approval follows acknowledgement, never just ReviewDraw. Decision time starts at acknowledgement and ends before sending approval. A separate fence measures D draw observation to acknowledgement.
- In phases, Enter brackets the submitting key handler. Rules, Plan, Project, Append, Spawn, ShellSpawn, Review, Execute and Replace give durations to the matching end. The third command waits behind work. Finished ends worker execution, not presentation. Compare the next edit to idle separately.
- Each attempts_ms row identifies a logical request and its attempt. Only attempt one serializes. Connect ends at TLS setup. Write ends at the last successful write. First measures the wait for TLS data. Text starts at that first read. Model, pump and ui are consecutive internal hops. Hold and visible use the fixture clock, split at the first text write. The retry carries the same body but a different attempt number. Don't add those spans to the internal clock.

### Rebuilding the pairs

Use separate clean checkouts. BASE is e1a71b995d85c5441a64cfdffffcb52c5549c9e3. The original retry series used c6ac021e4d423fd16f9bf4c11d3acd06f9715ee1 (same Blood sources as 4f05d4d1a4b1da17b890baa82e124b19c2d5535d). For the queued dispatch and relaunch recheck use 78f205ce5b8c7eac13974e0ddfff26cc899f61b3. Rebuild interactive. Run daily then phases, reverse that order, then repeat the first order. In each checkout, verify Blood 0.0.25, the committed tokenizer 0.2.0 and lock. Leave caches alone. The wrapper checks before building each target with --release --frozen and the repository OpenSSL wrapper. Finish all builds before timing.

~~~sh
blood --version
blood pkg fetch
git diff --exit-code HEAD -- package.lock
./dev build integrity
./dev build tui
./dev build desktop
./dev build interactive
~~~

From the candidate with BASE set to the absolute baseline directory:

~~~sh
python3 -B scripts/probe-frontend.py --stream 4096 --processes 3 . .
python3 -B scripts/probe-frontend.py --stream 4096 --processes 6 "$BASE" .
python3 -B scripts/probe-frontend.py --observer --stream 4096 --processes 6 .
python3 -B scripts/probe-frontend.py --processes 4 "$BASE" .
python3 -B scripts/measure-controls.py --paired "$BASE/dist/integrity" dist/integrity
python3 -B scripts/measure-controls.py --offsets dist/integrity
BLOOD_CC="$PWD/scripts/openssl-cc" blood test tests/interactive --release --show-output
~~~

Pair by trial index and mode, subtract side 0 from side 1. Observer pairs use one executable. Side 0 bypasses pulse recording and queue accounting, not the security guard or visible-answer and state checks. Compare stderr_bytes, process_cpu_ms (wait4 including startup), cpu_ms (ps over submit to idle), peak_bytes, rss and ms. The interactive test times uncontended queue accounting and counts allocations on its own thread. The offset sweep starts the writer at four offsets after an acknowledged review check. Do not compare those offsets to the ordinary two-second hold as if they used the same phase.

### Parallel distribution work

Paused. The future distribution owner can use the same BASE build recipe above in a fresh checkout. Run the signed-out shipping PTY and the release launcher checks, not the authenticated fixture. For a local launch, set app to the absolute path to either dist/magi-code-blood or dist/magi-code-blood-desktop before changing directory. Use a new sample for each launch. Do not sign in.

~~~sh
python3 -B scripts/check-context-ui.py dist/magi-code-blood
python3 -B scripts/check-seatbelt.py dist/magi-code-blood
python3 -B scripts/check-seatbelt.py dist/magi-code-blood-desktop
sample=$(mktemp -d)
mkdir -p "$sample/home/.agents/skills" "$sample/state" "$sample/project/.agents/skills"
( cd "$sample/project" && env -i PATH=/usr/bin:/bin TERM=xterm-256color HOME="$sample/home" MAGI_CODE_BLOOD_HOME="$sample/state" "$app" )
~~~

Record the first setup failure, OS, hardware, toolchain, launch path and within-host comparison. Recheck affected launchers after integration. Keep setup, real interaction and live-provider evidence separate.

## Daily performance replay

Follow the interactive prerequisites above. Use `./dev ui daily` for mixed results, a supervised change and Stop, or `./dev ui pressure` for Stop behind a blocked pump. All three run in the existing interactive lane. No speed threshold. For more shapes on that same build:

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

For the historical #93 layout comparison only, use three clean worktrees: BASE at d2044af, TRACE at 0aec12e and the candidate. In each run Quick start through fetch, resetting BLOOD_CC. Build integrity and tui in BASE and candidate, interactive in TRACE and candidate. Use `./dev build` with one target at a time. Do not substitute the shipping apps for interactive. From the candidate with absolute paths in BASE and TRACE:

~~~sh
python3 -B scripts/probe-frontend.py --stream 4096 --processes 3 "$TRACE" "$TRACE"
python3 -B scripts/probe-frontend.py --stream 4096 --processes 10 "$TRACE" .
python3 -B scripts/probe-frontend.py --processes 10 "$BASE" .
python3 -B scripts/measure-controls.py --paired "$BASE/dist/integrity" dist/integrity
blood profile integrity.layout_profile --lines --release --limit 8
~~~

Run the last command in TRACE too. This pure layout profile uses no account, provider or UI. The paired stream driver alternates trial order. Each `trial index side` precedes one fresh guarded process per adapter. Pair side 1 minus side 0 by index and adapter, not line number. Require both outcomes and a successful exit. Discard no failed trials. Compare actual bytes in memory inside a single disposable project. Don't compare request lengths from different temporary paths as if the bodies were identical. The controls command prints four paired samples per shape. Writer time ends at the second actor's acknowledgement, before the first actor reports cancellation.

## File review verification

Blood 0.0.30 supplies `diff` to magi.tools. It declares no capabilities. The resolver requires FFI permission for its ten callback exports. The manifest lists those exact symbols; no new native source or library. Production uses Blood unified formatting and row parsing. Tests reconstruct supported changes with `apply_unified`. Never install a displayed patch.

Run `./dev native integrity test_review`, then `./dev native --run-only integrity test_isolation` and `./dev native --run-only https test_context_review_control` on that build. Leave both full suites to CI. For release measurements run `python3 -B scripts/probe-review.py` from the checkout containing dist/integrity. It uses disposable actors and prints timings, sampled resident memory and raw patch sizes only. See [release evidence](review-measurements.md).

Never put synthetic authentication in a shipping launcher environment. `serve_live` restores production endpoints regardless of the setup client. For interactive loopback tests, use a separate test-only build that explicitly runs `serve` under the fixture CA and a verified loopback-only client. Confirm loopback capture before interaction. Do not modify system trust.

## M8 platform checks

Fresh checkout at db5cf56 on an existing development Mac, not a clean machine. Apple command line tools, Blood 0.0.22, Python 3, Homebrew and OpenSSL 4.1.1 were already installed. No system trust changes. A second host was not available.

| Platform | Terminal | Desktop | Transport | Isolated |
| --- | --- | --- | --- | --- |
| macOS 27.0.1 arm64 | Release built, signed-out PTY and guarded turns exercised | Release built, signed-out startup, headless turns and wake exercised | OpenSSL 4.1.1, system roots ready, verified private HTTPS | Native probes passed; nested sandbox_apply refused (71), no fallback |
| Intel macOS, Linux, Windows | Untested | Untested | Untested; fallback C test does not prove app support | Untested |

In both guarded adapters, project 東京 remembered Workspace after restart. Two file changes needed no decisions. One shell request needed one decision. A different directory still asked before editing. Native desktop startup was a process smoke test, not a visual check.

For [physical QA #52](https://github.com/magimetal/magi-code-blood/issues/52), use the [guarded foreground runs](#foreground-approvals-and-stop) with a human present. Record revision, OS, terminal, devices and scaling. Check held keys across Inspect and Allow, grant/revoke, Escape, Stop, Unicode paste and composition, drag-out, focus changes, resize and recovery. Verify final bytes and journal. Do not substitute headless events for physical input or [live account checks #32](https://github.com/magimetal/magi-code-blood/issues/32).
