# magi-code agent guide

Blood coding agent with two binaries: `magi.tui.main` and `magi.desktop.main`. Shared behavior belongs in `packages/core` and `packages/app`; both front ends draw the shared stage and forward input.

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
- See [architecture](docs/architecture.md) for boundaries; the README is an overview.
