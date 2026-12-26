# Usage

## Sign in

> [!WARNING]
> Blood's TLS and cryptography are unaudited. Sign in at your own risk. To try the agent without an account, run the offline tests in [Quick Start](../README.md#quick-start).

Enter `/login` and submit it. magi-code opens the ChatGPT sign-in page in your browser and also shows its address. The browser returns to port 1455 on your computer, so that port must be free. Press Esc to cancel.

`/logout` deletes the saved sign-in.

## Give it work

Type a task and press Enter. Press Shift-Enter for a new line. Some terminals do not report Shift with Enter; use Alt-Enter there.

Type `/` to see all slash commands above the prompt. Keep typing to filter by prefix, and use Up or Down to move the highlight. Enter or Tab fills in the highlighted command without running it. Press Enter again to run it, or add arguments first. Esc closes the picker without changing your text.

You can send more prompts while a turn runs. They wait in order. Esc stops the running turn.

Tool cards in the transcript show a call number, the tool name, and its status. Each card separates the script (or raw arguments), the functions it calls (`STEP`), and the result or error. Long scripts and results are shown as previews; press Ctrl-O to expand or collapse them.

When there’s room, the prompt status shows the model, reasoning effort, cache percentage, and token counts: `gpt-6.2-sol (high) 75% cache, 4906 in, 20 out`. The cache percentage and `in` count are for the latest completed model request; `out` is the total for the session. A new session shows `0% cache, 0 in, 0 out`.

In the desktop app, Command-V pastes. Command-C copies the last answer, or the sign-in address during a sign-in.

## Choose the model

`/model` lists the models that the server offers to your account, each with the reasoning efforts that it accepts. Choose one with Up, Down and Enter, or click it in the desktop app. The effort stays the same if the new model accepts it. Otherwise the model uses its own default.

To skip the list, type the name. The effort is optional:

```text
/model gpt-6.2-sol high
```

magi-code refuses a name or an effort that is not in the list. If it cannot get the list, for example without a network, it uses your choice and tells you that the choice is not checked. The choice is saved.

`/model` waits for a running turn to end. Without a saved choice, the model is `gpt-6.2-sol`.

## Change reasoning effort

`/effort` opens a picker for the current model's supported reasoning levels. The current setting is highlighted. Choose with Up, Down and Enter, or click a level in the desktop app. Choose `default` to let the model use its own default.

You can also type `/effort high` to set a supported level directly, or `/effort default` to clear the override. The change is saved and takes effect after the running turn without switching models.

## Sessions

magi-code saves a session when you send its first prompt. `/sessions` lists the newest 50. Choose one with Up, Down and Enter, or click it in the desktop app. An old session continues in the directory where it started.

While a session opens or `/new` starts, you can edit your draft. Enter keeps it in place. Check the directory and press Enter again after the switch. If the switch fails, choose another session or press Ctrl-S to confirm the directory still on screen. Confirmation never sends the draft.

### When saving fails

The turn stops. Check the transcript for unsaved results and rejected prompts. New prompts and session changes wait for your decision:

- Use `/save` or press Ctrl-S outside settings to retry storage. This does not run tools or contact the model. Use `/restore` to edit the oldest rejected prompt, then check the destination before sending.
- Use `/abandon` to discard unsaved events and start fresh. This cannot undo file changes or commands. The saved part of the previous session stays on disk.
- Stop work and resolve save failures before quitting. Closing the window or terminal can bypass the prompt. The worker tries to save once more and reports failure on standard error with a nonzero exit status. A crash or forced exit can lose unsaved data.

After interruption, check files and commands before repeating work. A step records a request, not its outcome. A missing result can mean a change already happened.

Saving does not confirm a failed switch. If both actions are necessary, press Ctrl-S to save, check the directory after saving, then press Ctrl-S to confirm. Enter sends the draft.

When a cancelled or failed turn ends with only your prompt, the text stays in the local transcript. It does not go into later requests. Submit it again if you still want it to run. Completed tool results remain in context.

## Project rules

Put an `AGENTS.md` in the directory where you start magi-code. Its text goes to the model with every request. If it is longer than 64 KiB, the middle is cut out.

## Skills and settings

magi-code discovers [Agent Skills](https://agentskills.io/specification) in this order:

1. `.agents/skills` at the session's Git repository root, or in the session directory if it isn't in a Git repository.
2. `~/.agents/skills`, even when `MAGI_CODE_BLOOD_HOME` is set.
3. Additional directories from `/settings`, in the order listed.

Each root can contain `<skill-name>/SKILL.md` or `<group>/<skill-name>/SKILL.md`. A valid descriptor has YAML frontmatter with `name` (matching its directory) and `description`. The first valid skill with a given name wins. Only names, descriptions and paths go into the system prompt; the model reads the full file when it needs the skill. Discovery runs again for each new turn. Invalid or unreadable descriptors are skipped, and the prompt catalog is capped at 32 KiB.

Open `/skills` to choose which discovered skills magi-code shows the agent. Use Up and Down to select a row, then Enter to toggle it. In the desktop app, you can also click a row to toggle it. Esc closes the picker.

- **Default for all skills** starts on. Turn it off to hide every skill without an individual override, including newly discovered skills.
- Toggling an individual skill saves an override. Overrides stay in place when the default changes. Press Backspace on a skill to make it follow the default again.

Changes save automatically and apply to subsequent turns. The picker lists skills available in the current session's directory; preferences are saved by skill name and shared across sessions. Disabled skills are omitted from the system prompt's skill list. This does not block file access or remove skill content already in the conversation.

Open `/settings` to edit **Additional skill directories**. Enter adds a line. Enter one absolute or `~/` path per line, including paths with spaces. Save with Ctrl-S (or Command-S or the Save button on desktop). Esc discards unsaved edits; an empty list removes the extra roots. A submitted save runs in the engine's command queue and applies to subsequent turns.

## Files

| Path | Content |
| --- | --- |
| `~/.magi-code-blood/auth.json` | Sign-in tokens, readable only by you |
| `~/.magi-code-blood/settings.json` | Model, effort, skill preferences, and additional skill directories |
| `~/.magi-code-blood/sessions/*.jsonl` | One file for each session |

Set `MAGI_CODE_BLOOD_HOME` to use another directory. Sessions contain your prompts, scripts, and results in plain text. New tool steps are saved as one `ToolStep` record per line, with the call ID, function name, and file path or first line of the shell command. Those steps also appear when you reopen a session. Older sessions did not record individual steps.

For example, to find file reads across saved sessions:

```sh
grep -F '"ToolStep"' ~/.magi-code-blood/sessions/*.jsonl | grep -F '"tool":"read"'
```

## Remove the gap above the blood

A terminal can keep empty space around its text. In Ghostty, this setting lets the blood reach the top of the window:

```text
window-padding-color = extend
```

It applies to every program that you run in Ghostty.
