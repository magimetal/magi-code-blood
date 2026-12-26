# Security

magi-code: Blood Edition is an experimental preview. It is not for production use. Send reports for the current `main` branch, or include the older revision where you found the issue.

## Report a vulnerability

Use [GitHub's private vulnerability reporting form](https://github.com/magimetal/magi-code-blood/security/advisories/new). If the form is not available, open an issue asking for a private contact. Do not include the vulnerability details in that issue.

In a private report, include the affected commit, Blood version, operating system, and steps to reproduce the issue in a disposable project. Remove access tokens, authorization callback URLs, and any private session contents from logs or screenshots. Do not attach `auth.json` or full session files.

## Known limitations

Local file review can display private working changes. Its comparisons are transient, not a secure erase mechanism. Screen capture, terminal scrollback and process memory can expose displayed text. Session logs still contain plaintext prompts, script literals and tool results. Shell access can bypass file rules. See [review limits](docs/execution-controls.md#local-file-review).

- The JavaScript child isolates engine crashes, not host tools. Supervised asks before writes and commands. [Permission settings](docs/usage.md#execution-controls) can remove those prompts. Direct shell commands have your privileges and can bypass every file rule, read credentials and change settings. Do not run untrusted commands. Use private local application storage outside untrusted projects. Session locks coordinate cooperating apps, not hostile processes.
- [Isolated](docs/isolation.md) uses deprecated macOS sandbox-exec for file tools and shell, not the entire app. No Direct fallback. Use a dedicated local workspace without secrets, aliases to private files, external hard links, nested mounts or concurrent writers. Keep executable and private state outside. Shell can destroy workspace data, including project instructions and code you might run later. Inspect changes before trusting them. Stop cannot roll back effects.
- **No production sandbox yet.** Isolated is a single-process preview. File workers have no shell launch rule. Their profile still covers the whole project. A compromised worker could ignore approval messages or lie about effects. Closing inherited descriptors does not sandbox the interpreter. Neither app provides a guest, snapshot, import review or crash-safe teardown. See [capability matrix](docs/isolation.md#production-gate).
- Experimental. Live TLS and PKCE use Homebrew OpenSSL on Apple silicon macOS. No fallback. [Transport boundaries](docs/secure-transport.md) include fixed endpoints, direct connections and system PEM roots, not personal Keychain trust. Keep Homebrew and macOS updated. This integration and [Blood cryptography](https://github.com/anomalyco/blood/blob/v0.0.22/.github/SECURITY.md) remain unaudited. Not for production.
- Keep browser handoff, clipboard, callback and credential files private. Never attach them or session data to reports. Provider errors use fixed messages. Ordinary prompts, replies and tool output can contain private data and persist in history.
- Sessions store prompts, scripts, and tool results in plain text. Treat session files as private.

Run the offline tests in [Quick Start](README.md#quick-start) to try the agent without credentials.
