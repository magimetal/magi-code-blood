<h1 align="center">🩸 magi-code: Blood Edition</h1>

<p align="center">
  <strong>A coding agent for your terminal and desktop, written in <a href="https://blood-lang.org">Blood</a>.</strong><br>
  Review edits as Codex works and pick up the same conversation in either app.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/usage.md">User guide</a> ·
  <a href="docs/code-mode.md">Code Mode</a> ·
  <a href="#reusable-blood-packages">Packages</a> ·
  <a href="docs/development.md">Development</a> ·
  <a href="SECURITY.md">Security</a>
</p>

<p align="center">
  <a href="docs/images/desktop.png"><img src="docs/images/desktop.png" alt="Desktop app showing a test failure, the fix and a passing test, with blood running down the window" width="100%"></a><br>
  <sub>In this early demo and its <a href="docs/images/terminal.png">terminal version</a>, a local stand-in plays the model. The edit and test runs are real.</sub>
</p>

We rebuilt [magi-code](https://magi-code.app) in Blood around one provider, Codex, and one tool, `code_mode`. It bleeds while it works. On the desktop, drops merge and leave tracks down the window. In the terminal, they drip from the top edge.

## Highlights

- **[Code Mode](docs/code-mode.md).** One JavaScript call can run a failing test, edit the file and rerun the test. Only the two exit codes need to go back to Codex.
- **See what ran.** Press Ctrl-O to see the script, each step's outcome and the returned text. You can spot a failed command even if the script succeeded.
- **Review edits.** When prompted, compare the proposal with the file on disk. Approving a preview doesn't approve the edit. [`/diff`](docs/usage.md#review-file-changes) shows `write` and `edit` attempts from the last completed turn, not changes made through the shell.
- **Try another approach.** [Fork a session](docs/usage.md#sessions) at an earlier turn without losing the original conversation. Both sessions use the files as they are now.
- **Keep the output you need.** [Compact a conversation](docs/usage.md#inspect-and-reduce-context) without deleting the original history. You can bring a saved test result back for one turn without rerunning the test.

## Screenshots

| Terminal transcript | Expanded tool call | Project permissions |
| --- | --- | --- |
| [![Terminal transcript with a failed route check](docs/images/transcript/integrated/t-ordinary.png)](docs/images/transcript/integrated/t-ordinary.png) | [![Desktop transcript with the script and its results](docs/images/transcript/integrated/d-expanded.png)](docs/images/transcript/integrated/d-expanded.png) | [![Project permissions in desktop Settings](docs/images/settings/desktop-after.png)](docs/images/settings/desktop-after.png) |

## Quick start

> [!WARNING]
> **Experimental preview. Not for production.** Use trusted projects only. The default, Direct + Supervised, allows ordinary project reads and asks before writes and shell commands. Direct commands run with your privileges and can bypass file permissions set in the app. The JavaScript process is not a sandbox. The [OpenSSL integration](docs/secure-transport.md) and Blood dependencies remain unaudited.

You'll need an Apple silicon Mac, Apple Clang 17+ (from Apple's Command Line Tools), Homebrew and [Blood 0.0.30](https://github.com/anomalyco/blood/releases/tag/v0.0.30). Blood also supports upstream Clang 18+ for macOS and Linux arm64 targets; this app’s OpenSSL wrapper uses `/usr/bin/clang`. From the repository root:

```sh
brew install openssl
export BLOOD_CC="$PWD/scripts/openssl-cc"
export BLOOD_TOOLCHAIN=0.0.30
export BLOOD_TOOLCHAIN_AUTO=0
blood --version  # expect 0.0.30
blood pkg fetch
blood check
```

Build both apps, then launch either one from this checkout. This example keeps your first session in a private temporary directory.

```sh
mkdir -p dist
blood build magi.tui.main --release --frozen -o dist/magi-code-blood
blood build magi.desktop.main --release --frozen -o dist/magi-code-blood-desktop
preview_home=$(mktemp -d)
MAGI_CODE_BLOOD_HOME="$preview_home" ./dist/magi-code-blood
# Or: MAGI_CODE_BLOOD_HOME="$preview_home" ./dist/magi-code-blood-desktop
```

Enter [`/login`](docs/usage.md#sign-in) and sign in with your ChatGPT subscription in the browser. You don't need an API key. Try asking:

> Where does the terminal app handle Ctrl-O? Trace it back to the shared code.

Type `/` to browse commands. Press Esc to stop a turn. Enter `/quit` to exit.

To run the [offline tests](docs/development.md#commands) without signing in, use `blood test packages` from the repository root.

## Start with a task

After signing in, launch either app from the project directory. Use the same `MAGI_CODE_BLOOD_HOME` if you set one for sign-in.

```sh
./dist/magi-code-blood --prompt "Fix the failing tests"
./dist/magi-code-blood-desktop --prompt "Review this project"
```

The app fills the prompt box, sends the text once when ready and stays open for review, Stop and follow-ups. A leading slash is [literal text](docs/usage.md#start-with-a-task). If you're signed out or startup blocks the send, use `/restore` to recover the draft. Signing in won't send it.

Pass one nonblank argument. A missing or blank value or a repeated flag prints usage and exits with an error. **Keep secrets out of `--prompt`.** Shell history and process listings can expose the command line.

## Everyday use

| I want to... | In either app |
| --- | --- |
| [Choose a model](docs/usage.md#choose-the-model) | Use `/model` and `/effort`. Check [speed options](docs/usage.md#choose-codex-speed) with `/fast status` or `/ultrafast status`. |
| [Resume a conversation](docs/usage.md#sessions) | In `/sessions`, press I to read a conversation locally or Enter to open it. Use `/continue` to decide whether to share that history with Codex. |
| [Inspect the next request](docs/usage.md#inspect-and-reduce-context) | Press Ctrl-K with a draft in place. Use `/compact` to preview a shorter history. |
| [Give Codex project rules](docs/usage.md#project-rules) | Put `AGENTS.md` in the launch directory. Choose which [skills](docs/usage.md#skills-and-settings) Codex sees with `/skills`. |
| [Set limits](docs/usage.md#execution-controls) | Open `/settings` to set permissions and budgets for this session, this project or all projects. |
| [Allow project edits](docs/usage.md#permissions) | Check the path in `/permissions workspace`. Press Ctrl-U for this session, Ctrl-W to save for this project, or Esc to cancel. Shell commands still ask unless a session rule overrides the preset. |

On the default model, [automatic compaction](docs/usage.md#change-context-settings) uses an estimate to decide when to shorten tool output. It makes no extra provider calls and imposes no input ceiling. Back up older sessions before upgrading. Older binaries can't read sessions with checkpoints.

## Safety and storage

Both apps use `~/.magi-code-blood` by default, separate from the Rust edition. Set `MAGI_CODE_BLOOD_HOME` to use another directory, as in the quick start. Keep it private and outside your project. It holds credentials and [plain-text session files](docs/usage.md#files) with prompts, scripts and results.

Full Access can remove approval prompts. The optional [macOS Isolated preview](docs/isolation.md) restricts individual operations, not the whole app. Keep the executable and app data outside the project. The preview shell can't start child processes or use the network. If isolation is unavailable, magi-code refuses the operation rather than switching to Direct. See [Security](SECURITY.md) for limits and private reporting.

## Reusable Blood packages

These libraries work without either app. Each linked README includes or links to a manifest and an example for Blood 0.0.30. Replace `FULL_COMMIT_SHA` with the full commit you reviewed. Links to external repositories point to the commit the app uses. See [package checks](docs/development.md#check-packages-before-sharing).

| Package | What it does |
| --- | --- |
| [`codemode`](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/packages/codemode/README.md) | Runs JavaScript in a child process and calls host functions you supply. See the [install and example](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/README.md). |
| [`codex`](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md) | Handles ChatGPT sign-in, lists models and streams Codex replies. Experimental and unaudited; requires OpenSSL and explicit FFI approval. |
| [`anthropic_messages`](packages/anthropic_messages/README.md) | Encodes Messages request blocks and decodes streamed replies with caller-owned transport. |
| [`openai_compat`](packages/openai_compat/README.md) | Encodes and decodes streamed Chat Completions with caller-owned transport. |
| [`gore`](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/README.md) | Simulates blood and paints it into an RGBA buffer without external dependencies. |
| [`proctail`](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/README.md) | Runs cancellable commands, keeps the latest output and counts discarded bytes. |
| [`skillmd`](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/README.md) | Finds skills across directories and parses `SKILL.md` metadata. |

## Development

Both apps share [one agent loop and one interface](docs/architecture.md). See the [development guide](docs/development.md) for `./dev` builds, offline tests and [package checks](docs/development.md#check-packages-before-sharing). Linux, Windows and desktop input methods remain untested.

## License

Copyright (C) 2026 magimetal and contributors.

| Part | License |
| --- | --- |
| [`codemode`](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/LICENSE), [`codex`](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/LICENSE), [`gore`](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/LICENSE), [standalone `proctail`](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/LICENSE), [standalone `skillmd`](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/LICENSE) | `Apache-2.0` |
| [PsychoScript](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/LICENSE) ([vendor notes](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/VENDOR.md)) | `MIT` |
| Everything else, including both apps | [`AGPL-3.0-or-later`](LICENSE) |

Previously published in-tree copies of `skillmd` and `proctail` remain AGPL-3.0-or-later.
