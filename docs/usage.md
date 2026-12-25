# Usage

## Sign in

Type `/login`. bcode opens the ChatGPT sign-in page in your browser and also shows its address. The browser returns to port 1455 on your computer, so that port must be free. Press Esc to cancel.

`/logout` deletes the saved sign-in.

## Give it work

Type a task and press Enter. Press Shift-Enter for a new line. Some terminals do not report Shift with Enter; use Alt-Enter there.

You can send more prompts while a turn runs. They wait in order. Esc stops the running turn.

The transcript shows the model's thoughts, each script, and each function that the script calls. Long scripts and results are shortened. Ctrl-O shows them in full.

In the desktop app, Command-V pastes. Command-C copies the last answer, or the sign-in address during a sign-in.

## Choose the model

```text
/model gpt-5.6-sol high
```

The first word is the model and the second is the reasoning effort. Without an effort, the model uses its own default. bcode sends both words unchanged, so a wrong name fails on the next turn. The choice is saved.

## Sessions

bcode saves a session when you send its first prompt. `/sessions` lists the newest 50. Choose one with Up, Down and Enter, or click it in the desktop app. An old session continues in the directory where it started.

## Project rules

Put an `AGENTS.md` in the directory where you start bcode. Its text goes to the model with every request. If it is longer than 64 KiB, the middle is cut out.

## Files

| Path | Content |
| --- | --- |
| `~/.bcode/auth.json` | Sign-in tokens, readable only by you |
| `~/.bcode/settings.json` | Model and effort |
| `~/.bcode/sessions/*.jsonl` | One file for each session |

Set `BCODE_HOME` to use another directory. Sessions contain your prompts, the scripts and their results in plain text.

## Remove the gap above the blood

A terminal can keep empty space around its text. In Ghostty, this setting lets the blood reach the top of the window:

```text
window-padding-color = extend
```

It applies to every program that you run in Ghostty.
