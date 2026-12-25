# Usage

## Sign in

> [!WARNING]
> This describes the sign-in flow, not a preview setup step. Do not use real ChatGPT credentials: Blood's TLS and cryptography are unaudited. Use the [offline Quick Start](../README.md#quick-start) instead.

Type `/login`. magi-code opens the ChatGPT sign-in page in your browser and also shows its address. The browser returns to port 1455 on your computer, so that port must be free. Press Esc to cancel.

`/logout` deletes the saved sign-in.

## Give it work

Type a task and press Enter. Press Shift-Enter for a new line. Some terminals do not report Shift with Enter; use Alt-Enter there.

You can send more prompts while a turn runs. They wait in order. Esc stops the running turn.

The transcript shows the model's thoughts, each script, and each function that the script calls. Long scripts and results are shortened. Ctrl-O shows them in full.

In the desktop app, Command-V pastes. Command-C copies the last answer, or the sign-in address during a sign-in.

## Choose the model

`/model` lists the models that the server offers to your account, each with the reasoning efforts that it accepts. Choose one with Up, Down and Enter, or click it in the desktop app. The effort stays the same if the new model accepts it. Otherwise the model uses its own default.

To skip the list, type the name. The effort is optional:

```text
/model gpt-6.2-sol high
```

magi-code refuses a name or an effort that is not in the list. If it cannot get the list, for example without a network, it uses your choice and tells you that the choice is not checked. The choice is saved.

`/model` waits for a running turn to end. Without a saved choice, the model is `gpt-6.2-sol`.

## Sessions

magi-code saves a session when you send its first prompt. `/sessions` lists the newest 50. Choose one with Up, Down and Enter, or click it in the desktop app. An old session continues in the directory where it started.

## Project rules

Put an `AGENTS.md` in the directory where you start magi-code. Its text goes to the model with every request. If it is longer than 64 KiB, the middle is cut out.

## Files

| Path | Content |
| --- | --- |
| `~/.magi-code-blood/auth.json` | Sign-in tokens, readable only by you |
| `~/.magi-code-blood/settings.json` | Model and effort |
| `~/.magi-code-blood/sessions/*.jsonl` | One file for each session |

Set `MAGI_CODE_BLOOD_HOME` to use another directory. Sessions contain your prompts, the scripts and their results in plain text.

## Remove the gap above the blood

A terminal can keep empty space around its text. In Ghostty, this setting lets the blood reach the top of the window:

```text
window-padding-color = extend
```

It applies to every program that you run in Ghostty.
