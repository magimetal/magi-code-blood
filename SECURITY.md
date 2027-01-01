# Security

magi-code: Blood Edition is an experimental preview. It is not for production use. Send reports for the current `main` branch, or include the older revision where you found the issue.

## Report a vulnerability

Use [GitHub's private vulnerability reporting form](https://github.com/magimetal/magi-code-blood/security/advisories/new). If the form is not available, open an issue asking for a private contact. Do not include the vulnerability details in that issue.

In a private report, include the affected commit, Blood version, operating system, and steps to reproduce the issue in a disposable project. Remove access tokens, authorization callback URLs, and any private session contents from logs or screenshots. Do not attach `auth.json` or full session files.

## Known limitations

Local file review can display private working changes. Its comparisons are transient, not a secure erase mechanism. Screen capture, terminal scrollback and process memory can expose displayed text. Session logs still contain plaintext prompts, script literals and tool results. Shell access can bypass file rules. See [review limits](docs/execution-controls.md#local-file-review).

- The JavaScript child isolates engine crashes, not host tools. Supervised asks before writes and commands. [Permission settings](docs/usage.md#execution-controls) can remove those prompts. Direct shell commands have your privileges and can bypass every file rule, read credentials and change settings. Do not run untrusted commands. Use private local application storage outside untrusted projects. Session locks coordinate cooperating apps, not hostile processes.
- [Isolated](docs/isolation.md) uses deprecated macOS sandbox-exec for file tools and shell, not the entire app. No Direct fallback. Use a dedicated local workspace without secrets, aliases to private files, external hard links, nested mounts or concurrent writers. Keep executable and private state outside. Shell can destroy workspace data, including project instructions and code you might run later. Inspect changes before trusting them. Stop cannot roll back effects.
- Native startup requires no VM, signing setup or daemon. Direct + Supervised is the default, not containment. Isolated file workers cannot launch a shell, but their profile covers the project. A compromised worker could ignore approvals or misreport effects. Closing inherited descriptors does not sandbox JavaScript. See [guarantees and limits](docs/isolation.md#guarantee-matrix).
- Experimental. Live TLS and PKCE use Homebrew OpenSSL on Apple silicon macOS. No fallback. [Transport boundaries](docs/secure-transport.md) include fixed endpoints, direct connections and system PEM roots, not personal Keychain trust. Keep Homebrew and macOS updated. This integration and [Blood cryptography](https://github.com/anomalyco/blood/blob/v0.0.30/.github/SECURITY.md) remain unaudited. Not for production.
- Keep browser handoff, clipboard, callback and credential files private. Never attach them or session data to reports. Provider errors use fixed messages. Ordinary prompts, replies and tool output can contain private data and persist in history.
- Sessions store prompts, scripts, and tool results in plain text. Treat session files as private.

Run the offline tests in [Quick Start](README.md#quick-start) to try the agent without credentials.

## What automated scanners report

Static scanners flag the features below. They are part of how magi-code works, so expect these findings to stay.

- **Shell and other programs.** The `bash` tool passes the model's command to `/bin/bash -c`. [Permission settings](docs/usage.md#execution-controls) decide whether it asks first. The app also starts its own executable again for the JavaScript child and the isolated workers, and Isolated runs `/usr/bin/sandbox-exec`.
- **Native code.** The app declares two native functions: `magi_open_authorization` opens the sign-in page, and `blood_ui_post_event` wakes the desktop window. The `codex` library calls OpenSSL and the macOS DNS service. Blood's terminal, window and diff packages also need native access. The desktop adapter, launcher and interactive fixture allow the `blood_ui_live_relayout_cb` callback; the tools manifest allows [ten `diff` callbacks](packages/tools/package.blood). Blood capabilities do not limit native code.
- **Direct system calls.** File tools use `std.os.Libc` to open directories one at a time without following links, starting at `/` or, in Isolated, at the workspace. They open files relative to the directory they checked. Some metadata checks use the full path.
- **BLAKE3 hashes.** These detect changed files and sessions, and identify cached or saved state. They do not protect passwords or keys, and they are not signatures.
