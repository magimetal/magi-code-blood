# magi-code agent guide

Blood coding agent with two binaries: `magi.tui.main` and `magi.desktop.main`.

## Architecture and packages

- Keep agent behavior in `packages/core` and shared front-end behavior in `packages/app`. Both front ends render the shared `Stage` and forward input. Keep agent logic out of the binaries.
- Blood's package ecosystem is young. When a component has a clear use outside magi-code, design it as a standalone Blood package. Keep magi-code-specific behavior in its owning package.
- Keep reusable packages independent of magi-code internals. Keep public APIs small and declare dependencies in `package.blood`.
- Before sharing a package, document how to add and use it, which Blood versions it supports, and any required capabilities. Verify that a separate Blood workspace can add and use it.

See [architecture](docs/architecture.md) for package boundaries and the [README](README.md) for a project overview.

## Package ownership

Use the [ownership map](docs/development.md#reusable-package-ownership) for each library's canonical repository, app integration, pin source and tests:

- `skillmd` owns skill metadata and discovery. The app owns roots, preferences and prompt content.
- `gore` owns the simulation and painting. The shared scene and both adapters decide how to display it.
- `proctail` owns process lifetime and bounded output. The app's tools own shell policy.
- `codemode` owns the script runner and child protocol. The app's tools own the host functions and their permissions.
- `codex` owns the provider client. The app owns session behavior and when to call it.

For app-only work, start at this checkout's root as usual. For a change that spans repositories, use the [dedicated parent](docs/development.md#cross-repository-work). Read each affected checkout's guide before editing. Keep Git and test commands in the checkout they target. If a required checkout is missing, report it. Do not widen permissions to reach it.

## Verify

Reproduce the problem first. Use `./dev help` and the [development guide](docs/development.md#commands) to choose checks. Skip the full baseline.

- While editing, run the narrowest relevant test, for example `./dev test packages/app/engine.blood -k 'an empty model'`. Widen reach for shared changes. Investigate failures and repeat the smallest useful case.
- Before pushing code, run `./dev quick` once and exercise the affected behavior. Use `./dev native` for offline regressions, `./dev ui --list` to choose journeys (both adapters for shared UI), and `./dev build` for affected release smoke tests. Use disposable homes and projects without live credentials. Keep callback port 1455 free across worktrees.
- For prose alone, check Markdown, links, changed examples and diffs. Check committed work with `git diff --check origin/main...HEAD`.
- Let GitHub run the full suite on the merge candidate. Reserve `./dev full` for diagnosis. Report the exact PR head, local results, CI link and pending checks without polling. Require all three workers and **Blood checks** to pass on the current candidate before merge.

## Blood conventions

- Use the toolchain pinned in `workspace.blood`. Prefer `std` and first-party packages; look up APIs with `blood guide` and `blood show --sig`.
- Mark visibility explicitly. Borrow by default; use views for reads and clone only when ownership must escape.
- Keep host effects behind services and test with offline layers such as `std.sys.MemFs`. Explain new capabilities or FFI; keep grants narrow.

## Rules checks cannot enforce

- Persist user input before provider work and tool calls before execution. Check cancellation around streaming and tool work. A retried stream must discard its partial output.
- Workers own execution. Never block the UI thread; bound tool and process work. `code_mode` is the only model-facing tool, and its host tools are not a sandbox.
- JSONL sessions are the durable record. Keep old sessions readable and UI state out of history and provider payloads.
- Keep credentials out of logs and fixtures. Blood TLS and crypto are unaudited; do not use them in production.
