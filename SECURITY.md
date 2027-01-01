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

- **Processes and native code.** Both apps run the helper programs and use the
  native interfaces listed below. Blood capabilities do not limit native code.
- **BLAKE3 hashes.** These detect changed files and sessions and identify cached
  or saved state. They do not protect passwords or keys, and they are not signatures.

### Programs the apps start

| Path | Program and authority |
| --- | --- |
| Code Mode | Magi starts its own executable as the JavaScript interpreter child. On macOS the fresh launcher replaces itself with the same executable in interpreter mode, with only the explicit standard descriptors and an empty environment. With Isolated selected, the interpreter starts in `/`. Code Mode is not a sandbox. The parent mediates the four host calls: `read`, `edit`, `write` and `bash`. |
| Direct shell | The `bash` host tool runs `/bin/bash -c` in the session's project directory, with the app's inherited environment. It can run other programs with your OS privileges. Check the command before approving it. |
| Isolated file and shell | Magi starts its own executable as a launcher in the project directory. It checks the workspace identity, then uses the Darwin spawn interface with `POSIX_SPAWN_SETEXEC` and `POSIX_SPAWN_CLOEXEC_DEFAULT` to replace that launcher with `/usr/bin/sandbox-exec`. A file job then runs Magi's own file worker with an empty environment. A shell job runs `/bin/bash --noprofile --norc`, with `PATH=/usr/bin:/bin`, `LC_ALL=C` and `HOME` and `TMPDIR` set to the project. The shell can replace itself with another allowed program. See [Isolated limits](docs/isolation.md#guarantee-matrix). |
| Codex sign-in | Magi asks macOS Launch Services to open the system-configured browser for the Codex authorization URL. Magi does not run a shell or put that URL in child arguments. The Codex transport starts no process. |

Magi owns the shell and tool children through Blood's process API. Code Mode
and shell capture terminate through their owned child handles. Stop is not a
rollback and is not a guarantee about processes outside the owned group or
cleanup after app death.

### Native interfaces

- [`magi.app`](packages/app/package.blood) declares `magi_open_authorization`.
  [The implementation](packages/app/browser.c) accepts a bounded URL with the
  Codex authorization prefix. It calls `CFURLCreateWithBytes`, `LSOpenCFURLRef`
  and `CFRelease` through CoreFoundation and CoreServices.
- [The Desktop adapter](packages/desktop/package.blood) calls
  `blood_ui_post_event` to wake the window. The Desktop adapter, launcher and
  interactive fixture allow `blood_ui_live_relayout_cb` on their `ui` dependency.
  The Terminal adapter uses Blood's terminal host and wake services, including
  `blood_term_wake`.
  The terminal, UI and diff packages require native access and own their
  platform bindings.
- The pinned Codex package declares `codex_ssl_*`: `codex_ssl_version`,
  `codex_ssl_ready`, `codex_ssl_lookup`, `codex_ssl_resolve`,
  `codex_ssl_release`, `codex_ssl_digest`, `codex_ssl_open`,
  `codex_ssl_handshake`, `codex_ssl_read`, `codex_ssl_write` and
  `codex_ssl_close`. Its C adapter loads OpenSSL and uses DNS-SD for IPv4
  name resolution on macOS. See [transport boundaries](docs/secure-transport.md).
- [The tools manifest](packages/tools/package.blood) allows these callbacks on
  `diff`: `blood_diff_abi_version`, `blood_diff_lines`, `blood_diff_patch`,
  `blood_diff_unified`, `blood_differ_free`, `blood_differ_lines`,
  `blood_differ_new`, `blood_differ_unified`, `blood_edit_find` and
  `blood_edit_replace`. The app uses the package's Blood functions for diffs.
- File tools use Blood's `std.os.Libc` directory and file operations. They open
  directories one at a time without following links, starting at `/` or at the
  isolated workspace. They open files relative to a checked directory. Some
  metadata checks use full paths. Slot operations use the standard library's
  descriptor-relative open, stat, rename and unlink, plus advisory file locks
  and process-group probes. These and the `std.sys.ProcSys` process operations
  are standard-library interfaces, not new Magi FFI symbols.

### Claude subscription fixtures

The route is unavailable in both apps until the separate live check in
[#32](https://github.com/magimetal/magi-code-blood/issues/32) is approved and
passes. Neither shipping entry point can activate the fixture composition.
Both refuse the fixture exec and inventory modes, and the shipping engine
has no Claude upstream. The source does not establish live CLI compatibility,
managed-policy behavior, billing or Anthropic approval.

The offline fixture starts an absolute fake CLI and an inert inventory
worker in a disposable project. It uses synthetic credentials only and
contacts a local test upstream, never Anthropic. The inventory lists
`code_mode` and denies execution. Magi alone dispatches host actions.

Stop ends the owned process group and closes the relay. An abrupt app exit or
a child that leaves its group is outside that cleanup guarantee. Private
instructions can remain on disk after an abrupt exit. See [scratch file
recovery](docs/usage.md#claude-fixture-scratch-files) and the [developer
fixture notes](docs/development.md#claude-subscription-fixtures).
