<h1 align="center">🩸 magi-code: Blood Edition</h1>

<p align="center">
  <strong>A coding agent that bleeds while it works.</strong><br>
  <a href="https://magi-code.app">magi-code</a>, remade from the ground up in <a href="https://blood-lang.org">Blood</a> for your terminal and your desktop.
</p>

<p align="center">
  <a href="docs/usage.md">Usage</a> ·
  <a href="docs/code-mode.md">Code mode</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="#reusable-blood-packages">Packages</a> ·
  <a href="docs/development.md">Development</a> ·
  <a href="SECURITY.md">Security</a>
</p>

<p align="center">
  <img src="docs/images/desktop.png" alt="The magi-code desktop app after it fixed a failing test, with blood running down the window behind the text" width="850">
</p>

You type a task. The model writes a script, magi-code runs it in your project, and the blood runs until the work is done. At rest it sets, and nothing is drawn.

## Why a second magi-code?

The [original](https://magi-code.app) is written in Rust and has many features. Blood Edition starts again with an empty directory and takes only the features that matter most today.

| Kept | Left out |
| --- | --- |
| Code mode, now the only tool | Separate file, search, web and image tools |
| Codex sign-in with a ChatGPT subscription | Claude, Antigravity and other providers |
| Saved sessions and context compaction | File rewind |
| `AGENTS.md` project rules, skill discovery and visibility | Hooks, MCP servers and themes |
| Terminal app and local file review | Subagents |

The desktop app and the blood are new. Both editions can be installed together, because Blood Edition keeps its files in `~/.magi-code-blood`.

## Highlights

- **One tool:** the model gets only `code_mode`. One script can read, edit, write and run commands, so related steps take one call instead of many.
- **Two apps, one core:** the terminal app and the desktop app share the agent, the sessions, the commands and the keys.
- **Codex integration:** sign in with `/login` using a ChatGPT subscription. No API key is needed.
- **Sessions:** each one is a plain JSON Lines file. Close the app, and open the session again later.
- **Blood application and HTTP client:** OpenSSL handles verified TLS and PKCE through a small C adapter. The macOS apps use native browser and window APIs.
- **Real gore:** the desktop blood is a simulation. Heavy drops run down the window, leave tracks and merge. A new turn or a failed tool makes it surge.

## Quick start

> [!WARNING]
> **Experimental preview. Not for production.** Work only in trusted projects. Direct + Supervised allows ordinary project reads and asks before writes and shell commands. Commands run with your privileges and can bypass file controls. JavaScript runs in a separate process, not a sandbox. OpenSSL handles live TLS. This integration and Blood dependencies remain unaudited.

On Apple silicon macOS, install Apple's command line tools (`xcode-select --install`) and [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25). Keep the compiler next to its `std-store` and put its directory on PATH.

Use [Homebrew](https://brew.sh/) for OpenSSL. If you already have a trusted SDK, skip the install and export [OPENSSL_PREFIX](docs/secure-transport.md#setup-and-supported-paths) before building. Keep the matching library installed for sign-in. See [tested platforms](docs/development.md#distribution-checks).

From the repository root, build either or both apps:

~~~sh
brew install openssl  # skip if installed
export BLOOD_CC="$PWD/scripts/openssl-cc"
unset BLOOD_TOOLCHAIN
export BLOOD_TOOLCHAIN_AUTO=0
blood --version  # expect 0.0.25
blood pkg fetch
blood check
mkdir -p dist
blood build magi.tui.main --release --frozen -o dist/magi-code-blood
blood build magi.desktop.main --release --frozen -o dist/magi-code-blood-desktop
~~~

Try one signed out. This creates an empty project and a temporary home, not a sandbox.

~~~sh
bin="$PWD/dist"
preview=$(mktemp -d) && mkdir "$preview/home" "$preview/state" "$preview/東京 project"
try_app() (
    cd "${preview:?}/東京 project" || exit 1
    HOME="$preview/home" MAGI_CODE_BLOOD_HOME="$preview/state" "$bin/$1"
)
try_app magi-code-blood
# Or: try_app magi-code-blood-desktop
~~~

Type a draft and clear it with Ctrl-C. Enter `/quit` and repeat the same `try_app` command to return. For regular use, run the executable from your trusted project without these overrides.

In a trusted project, preview `/permissions workspace`. Check the project path and press Ctrl-W to allow project edits across restarts, Ctrl-U for this session only, or Esc to cancel. Commands still ask unless a higher rule overrides this choice. See [reset and overrides](docs/usage.md#permissions).

Use `/settings` to review saved Global and Workspace choices. Session overrides expire when you leave. Full Access can remove prompts. The optional [macOS Isolated preview](docs/isolation.md) requires an executable and private state outside the project. It restricts individual operations, not the entire app. No child processes or network in the preview shell. If unavailable, it refuses rather than switching to Direct.

To use Codex, type `/login`, sign in through the browser with your ChatGPT subscription, then send a task. Use `/quit` to leave. See [Security](SECURITY.md) for known limitations and how to report a vulnerability.

<p align="center">
  <img src="docs/images/terminal.png" alt="The same task in the magi-code terminal app, with a rail of dripping blood at the top" width="850">
</p>

<p align="center"><sub>In both screenshots, a local stand-in plays the model. The scripts, the edit and the test runs are real.</sub></p>

## Commands and keys

| Command | Effect |
| --- | --- |
| `/new` | Start a session |
| `/sessions` | Open an old session |
| `/context`, Ctrl-K | Inspect next request; Ctrl-K keeps your draft |
| `/context settings` | Choose automatic policy, input limits and protected history |
| `/compact` | Preview and apply a smaller conversation view or restore originals. Files stay unchanged. |
| `/restore` | Recover a rejected prompt for editing, not a file or prior session state |
| `/diff` or Ctrl-D | Review the latest completed turn's writes and edits locally. No rollback. |
| `/login`, `/logout` | Sign in or out |
| `/model` | List the models and choose one |
| `/model name [effort]` | Choose a model by name |
| `/effort` | Choose a reasoning level for the current model |
| `/effort level` | Set a level directly, or use `default` to reset |
| `/skills` | Choose which [discovered skills](docs/usage.md#skills-and-settings) the agent sees. Visibility does not run a skill. |
| `/settings` | Skill directories, permissions, budgets, execution and context (Tab switches sections) |
| `/permissions`, `/budgets`, `/execution` | Preview or edit [execution controls](docs/usage.md#execution-controls) |
| `/quit` | Leave |

| Key | Effect |
| --- | --- |
| Enter | Send |
| Esc | Stop the turn |
| Ctrl-C | Clear the prompt, else stop, else quit |
| Ctrl-O | Show or hide full scripts and results |
| Page Up, Page Down, wheel | Scroll |

The [usage guide](docs/usage.md) has the rest: settings, files, project rules and a terminal tip.

**Experimental context policy:** [Check model coverage and recovery](docs/usage.md#inspect-and-reduce-context) before opening old sessions. Older binaries cannot read checkpoints. Original history stays on disk. Default `gpt-6.2-sol` lacks a verified encoding → no provider estimate or automatic reduction by default. To enable local planning, choose Local and set an explicit input ceiling. Local counts do not measure provider occupancy.

Before an Ask write, inspect the proposed change against the working file. Read access and permission to change it are separate. No read authority → no original text or counts. A stale decision cannot apply to a replacement proposal. See [review controls](docs/usage.md#review-file-changes) and [limits](docs/execution-controls.md#local-file-review).

## How it works

The terminal and desktop apps render the same `Stage` and forward input to it. `packages/core` owns the agent loop and sessions. `packages/app` owns the behavior shared by both front ends.

```mermaid
flowchart LR
    T[Terminal app] --> S[Shared stage and scene]
    D[Desktop app] --> S
    S -->|commands| E[Engine and agent loop]
    E -->|signals| S
    E <-->|Responses API| M[ChatGPT]
    E --> C[Script in a child process]
    C -->|read, edit, write, bash| E
```

The script process has no file, network or process access of its own. It asks magi-code to run each function, and a script that crashes the engine cannot take the app down with it.

## Reusable Blood packages

These libraries work in other Blood projects without the agent or either front end. Use Blood 0.0.25 and pin the library to a Git commit from this repository. Each package README has a manifest you can copy, the required capability grants, and an example you can run.

| Package | What it does |
| --- | --- |
| [`codemode`](packages/codemode/README.md) | Runs JavaScript in a child process and lets the caller answer named host functions. Blood fetches the vendored PsychoScript engine from the same Git commit. |
| [`codex`](packages/codex/README.md) | Signs in with a ChatGPT subscription, lists models, and streams Codex replies. The caller provides the HTTP services. Use codex.Verified with system roots. |
| [`gore`](packages/gore/README.md) | Simulates blood and paints it into RGBA pixels for a renderer. It needs no capabilities or other packages. |

Before sharing a commit, run `sh scripts/check-package-distribution.sh HEAD`. It installs each library from Git into a separate temporary project and runs its README example without credentials. See [the development guide](docs/development.md#check-packages-before-sharing) for details.

## Status

Blood Edition is young. Not tested yet: Linux, Windows, and input method text in the desktop app.

## License

Copyright (C) 2026 magimetal and contributors.

| Part | License |
| --- | --- |
| [`codemode`](packages/codemode/LICENSE), [`codex`](packages/codex/LICENSE), [`gore`](packages/gore/LICENSE) | `Apache-2.0` |
| [`vendor/psychoscript`](vendor/psychoscript/LICENSE) | `MIT` |
| Everything else, including both apps | [`AGPL-3.0-or-later`](LICENSE) |
