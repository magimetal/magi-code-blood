# magi-code agent guide

Blood coding agent with two binaries: `magi.tui.main` and `magi.desktop.main`.

## Architecture and packages

- Keep agent behavior in `packages/core` and shared front-end behavior in `packages/app`. Both front ends render the shared `Stage` and forward input. Keep agent logic out of the binaries.
- Blood's package ecosystem is young. When a component has a clear use outside magi-code, design it as a standalone Blood package. Keep magi-code-specific behavior in its owning package.
- Keep reusable packages independent of magi-code internals. Keep public APIs small and declare dependencies in `package.blood`.
- Before sharing a package, document how to add and use it, which Blood versions it supports, and any required capabilities. Verify that a separate Blood workspace can add and use it.

See [architecture](docs/architecture.md) for package boundaries and the [README](README.md) for a project overview.

## Verify

Run the narrowest relevant `blood test <target>` while editing. Before finishing, run from the repo root:

```sh
blood test packages
blood check
blood lint packages
git diff --check
```

Build affected binaries with `blood build <entry> --release` and exercise changed behavior with a temporary `MAGI_CODE_BLOOD_HOME` and no live credentials. See [development](docs/development.md) for guarded tests and the VM lane.

## Blood conventions

- Use the toolchain pinned in `workspace.blood`. Prefer `std` and first-party packages; look up APIs with `blood guide` and `blood show --sig`.
- Mark visibility explicitly. Borrow by default; use views for reads and clone only when ownership must escape.
- Keep host effects behind services and test with offline layers such as `std.sys.MemFs`. Explain new capabilities or FFI; keep grants narrow.

## Rules checks cannot enforce

- Persist user input before provider work and tool calls before execution. Check cancellation around streaming and tool work. A retried stream must discard its partial output.
- Workers own execution. Never block the UI thread; bound tool and process work. `code_mode` is the only model-facing tool, and its host tools are not a sandbox.
- JSONL sessions are the durable record. Keep old sessions readable and UI state out of history and provider payloads.
- Keep credentials out of logs and fixtures. Blood TLS and crypto are unaudited; do not use them in production.
