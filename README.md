<h1 align="center">🩸 bcode</h1>

<p align="center">
  <strong>A coding agent that bleeds while it works.</strong><br>
  Written in <a href="https://blood-lang.org">Blood</a>, for your terminal and your desktop.
</p>

<p align="center">
  <a href="docs/usage.md">Usage</a> ·
  <a href="docs/code-mode.md">Code mode</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="docs/development.md">Development</a>
</p>

<p align="center">
  <img src="docs/images/desktop.png" alt="The bcode desktop app after it fixed a failing test, with blood running down the window behind the text" width="850">
</p>

You type a task. The model writes a script, bcode runs it in your project, and the blood runs until the work is done. At rest it sets, and nothing is drawn.

## Highlights

- **One tool:** the model gets only `code_mode`. One script can read, edit, write and run commands, so related steps take one call instead of many.
- **Two apps, one core:** the terminal app and the desktop app share the agent, the sessions, the commands and the keys.
- **Your ChatGPT subscription:** sign in with `/login`. No API key is needed.
- **Sessions:** each one is a plain JSON Lines file. Close the app, and open the session again later.
- **Blood all the way down:** the agent, both interfaces, the HTTP client, TLS and the JavaScript engine are written in Blood.
- **Real gore:** the desktop blood is a simulation. Heavy drops run down the window, leave tracks and merge. A new turn or a failed tool makes it surge.

> [!WARNING]
> Scripts and `bash` run with your privileges, and bcode does not ask for approval. Your sign-in tokens travel over Blood's TLS, which is unaudited. Use bcode only in projects where you accept both risks.

## Quick start

You need [Blood](https://blood-lang.org) 0.0.22 and a ChatGPT subscription. bcode has been run only on macOS.

```sh
mkdir -p dist
blood build bcode.tui.main --release -o dist/bcode
blood build bcode.desktop.main --release -o dist/bcode-desktop
```

Start either program in the project that the agent must work in:

```sh
cd ~/my-project
/path/to/dist/bcode
```

Type `/login`, sign in through the browser, and then type a task.

<p align="center">
  <img src="docs/images/terminal.png" alt="The same task in the bcode terminal app, with a rail of dripping blood at the top" width="850">
</p>

<p align="center"><sub>In both screenshots, a local stand-in plays the model. The scripts, the edit and the test runs are real.</sub></p>

## Commands and keys

| Command | Effect |
| --- | --- |
| `/new` | Start a session |
| `/sessions` | Open an old session |
| `/login`, `/logout` | Sign in or out |
| `/model name [effort]` | Choose the model |
| `/quit` | Leave |

| Key | Effect |
| --- | --- |
| Enter | Send |
| Esc | Stop the turn |
| Ctrl-C | Clear the prompt, else stop, else quit |
| Ctrl-O | Show or hide full scripts and results |
| Page Up, Page Down, wheel | Scroll |

The [usage guide](docs/usage.md) has the rest: settings, files, project rules and a terminal tip.

## How it works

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

The script process has no file, network or process access of its own. It asks bcode to run each function, and a script that crashes the engine cannot take the app down with it.

Three packages do not depend on the app, so you can use them in your own Blood project:

| Package | What it does |
| --- | --- |
| [`codemode`](packages/codemode) | Runs JavaScript in a child process and answers its function calls |
| [`codex`](packages/codex) | Signs in with a ChatGPT subscription and streams replies |
| [`gore`](packages/gore) | Simulates blood and paints it into RGBA pixels |

## Status

bcode is young, and its name is a working name. Not tested yet: Linux, Windows, and input method text in the desktop app.

## License

No license is chosen yet. The JavaScript engine in `vendor/psychoscript` is [MIT licensed](vendor/psychoscript/LICENSE).
