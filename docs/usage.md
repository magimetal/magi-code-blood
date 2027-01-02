# Usage

## Sign in

> [!WARNING]
> Experimental, not for production. The [OpenSSL integration](secure-transport.md) and Blood dependencies remain unaudited. For offline use, see [Quick start](../README.md#quick-start).

Enter `/login` and submit it. magi-code opens the ChatGPT sign-in page in your browser and also shows its address. The browser returns to port 1455 on your computer, so that port must be free. Press Esc to cancel.

`/logout` removes the sign-in you saw when you requested it. A newer login stays in place, even for the same account. If the store is busy, wait for the other operation to finish and check the sign-in before retrying. Keep the browser address and clipboard private. Do not paste a callback into a prompt.

If the account changed, check the active account and conversation before sending again. A new request can send prior conversation history to that account. Use `/new` to start without it. Signing in does not resend a failed prompt or clear a draft.

If another window is renewing your login, the app shows “Refreshing sign-in” and clears it automatically. If it shows “Refresh incomplete”, use `/login`. An interrupted refresh can require sign-in even if you pressed Stop or no data reached the server. If storage failed, check directory permissions and free space first. Do not restore an old token file. `/logout` can also clear a matching interrupted refresh. An older empty lock file is upgraded automatically. If the app reports a private lock error, see [lock recovery](secure-transport.md#credential-continuity-and-recovery).

If secure transport is unavailable, history and local settings still work. Check the [OpenSSL installation and system roots](secure-transport.md). For certificate failures, check the clock and network. Do not disable verification. No proxy support.

### If the sign-in changes

A normal refresh needs no action. If a different window signs out or signs in again, even to the same account, the app pauses. During a tool review, Ctrl-R then Ctrl-L requests logout. If another writer is busy, check the notice and retry `/logout` after it finishes.

- **Not started:** Use `/restore` to bring back one prompt at a time, oldest first. Finish or copy your current draft before you do. Unsent prompts stay in memory with the original session. Restore them before quitting.
- **Already started:** Read the session and `/diff`. A completed write stays on disk. If a result is unknown, inspect the project before repeating the action. The app won't replay it.
- **Saved history:** You can read the transcript and open `/context` without signing in. After reopening a conversation or changing logins, check which login you want to use. Enter `/continue` or press Ctrl-P with your draft in place. Ctrl-Y allows future sends in this session to include prior messages and tool output. Esc cancels without changing the draft. If the login changes again, make a new choice. Use `/new` to start without that history.

Login, confirmation and restoration don't send a prompt. Review the text and submit it yourself.

## Start with a task

Run either command from the project directory. These examples assume the binaries are in `./dist`.

```sh
./dist/magi-code-blood --prompt "Fix the failing tests"
./dist/magi-code-blood-desktop --prompt "Review this project"
```

The app starts a fresh session and fills the editor. Once the session, sign-in and execution settings are ready, the app sends the task once. You don't need to press Enter unless the compatible destination does not fit in the window. In that case the draft stays in the editor; press Enter to send it. The selected model and normal permissions apply. Review changes, press Esc to stop or type a follow-up in the same window.

Quote the task as one shell argument. It can contain Unicode, embedded quotes, newlines or a leading dash. The editor handles it like pasted text and trims outer whitespace on submission. A leading slash stays literal: `--prompt "/quit"` sends the text to the model rather than closing the app. A repeated option or a value that's missing or blank after paste cleanup prints usage without the text and exits with status 2.

To send the literal text `--prompt` or `--prompt=second`, attach the value: `--prompt=--prompt` or `--prompt=--prompt=second`. With a space between the options, the app treats the second one as a repeated flag.

If you start editing or switch sessions first, the draft stays under your control. If you're signed out or startup blocks the send, read the notice, fix the problem and use `/restore` in the original session. If you switch away first, look for `(no words)` in the session picker. The app saves the session opening and model choice on departure, not the rejected text. Review the restored text and press Enter yourself. Signing in or reopening a session never triggers the launch task. Recover unsent text before quitting.

**Don't put secrets on the command line.** Your shell may save the command in its history. Other processes may see the arguments while the app runs. As with typed prompts, [session files](#files) store accepted text in plain text.

## Give it work

Type a task and press Enter. Press Shift-Enter for a new line. Some terminals do not report Shift with Enter; use Alt-Enter there.

Type `/` to see all slash commands above the prompt. Keep typing to filter by prefix, and use Up or Down to move the highlight. Enter or Tab fills in the highlighted command without running it. Press Enter again to run it, or add arguments first. Esc closes the picker without changing your text.

You can send more prompts while a turn runs. They wait in order. Esc stops the running turn without dropping queued prompts.

Switching sessions or starting a new one stops the running turn and keeps unstarted prompts with the original session. Return to that session and use `/restore` to edit them one at a time, oldest first. They are not sent automatically. Switching cancels a model or effort change that is still waiting for discovery. Check the footer before sending.

If the switch interrupts your first queued prompt, the original session appears as `(no words)` in the picker. The journal saves the session opening, model and effort, not the rejected prompt. Restore the prompts before quitting: their text stays in memory.

A tool card reports the recorded operations, for example **1 command failed · 3 reads completed**. A script can return normally after a command exits with an error. Even a failed command can change files. Missing outcomes are unknown, not successful. For an uncertain write, inspect the target and any hidden `.magi-recover-` copy before you retry.

Press **Ctrl-O** or click **Show details** to expand the transcript’s cards together. Clicking keeps the chosen card in view. Ctrl-O keeps the reading position or follows the tail. Scroll to see the tool name, script, ordered steps, recorded times, errors and returned text. When the call records a shell step, **Returned data** can show line breaks, a code and dropped bytes above the raw result. These values come from the script, not an independent check of the command. Use the recorded step for its outcome. The display cannot restore bytes cut before recording. Press Ctrl-O or click **Hide details** to collapse again. This does not decide a review or submit your draft.

Answers and progress use lightweight headings, lists, emphasis, inline code and triple-backtick fences. Use fences for literal multi-line examples and diffs. The transcript never applies Markdown to scripts or tool output.

When space permits, the footer shows the model, effort, next input estimate and measured usage. In `Last request: 4906 in (75% cached) · Session: 20 out`, the percentage is the cached share of the last completed request’s input, rounded to the nearest percent. It says nothing about the session’s cache rate or remaining context. With zero input the percentage reads `n/a`.

At 120 columns you might see `gpt-6.3-astra high Ultrafast Req 302561 in 99% cached Sess 76551 out`. `Req` describes the last completed request. `Sess` counts output across the session, including earlier turns after you reopen it. As space shrinks, the footer drops the estimate before the usage fields. Narrow screens favor the model. They keep effort and speed when they fit, or show speed alone if the model name is too long. `Ultrafast?` means availability is pending. `Ultrafast→Std` means the preference is saved but this request uses Standard. `Ultrafast` alone describes the request, not a provider confirmation.

Open `/context` for the cached count, last turn’s totals, session output and the next turn’s limits and sources. Use `/fast status` or `/ultrafast status` for the requested tier and the provider’s report.

In the desktop app, Command-V pastes. Command-C copies the last answer, or the sign-in address during a sign-in.

## Review file changes

Both apps use the same keys. Open `/diff` for the latest completed turn, even when signed out. If slash completion is open, Enter completes the command; press Enter again to run it. Ctrl-D opens it without replacing your draft. Neither action asks the provider or rereads files.

- Each new decision starts unarmed. Press Ctrl-R, then Ctrl-Y to allow once. Holding a key cannot approve the next decision, even on terminals without repeat flags. To approve with the pointer, press and release the primary button on **Allow once** or **Remember**. In the terminal, releasing a different button cancels the gesture. This needs no Ctrl-R. If the window resizes or the request changes, check the proposal again and make a fresh click. Enter and Space never approve. Esc denies; Ctrl-C stops.
- **Inspect** permits one local preview, not a script read or mutation. Ctrl-G cannot remember inspection. Denying inspection stops this attempt. At **write** or **edit**, check the quoted directory, complete target, proposed change and coverage before approving separately.
- Up/Down or wheel pages through text. Right jumps to a hunk; repeat for the next. Left returns to the target or list. In completed review, Tab selects the next attempt, including repeated paths. Esc closes this read-only view. Hunk headers give original and proposed starting lines. Signs mark additions and deletions. Non-ASCII and invisible characters use JSON escapes; a missing final newline has its own marker.
- **Metadata only** means no baseline was disclosed. Large, binary or long-line files may have no hunks. Automatic operations do not prompt for review. A stale target or changed permission invalidates approval → check current state and start a fresh request. Never replay an uncertain operation without checking the file.
- Compare proposals with outcomes. A denied proposal is not an applied edit. No content change differs from creating an empty file. Shell activity can change other files; it is not a file inventory. On missing outcomes, check storage status. `/save` retries storage only. Reload, revocation or eviction can leave only status. [Scope and retention](execution-controls.md#local-file-review).

## Inspect and reduce context

Use `/context` in either app. Press Ctrl-K to inspect an unsent draft without submitting it. Use Up/Down to scroll, Esc to close. If a completion list is open, Enter first completes the command. Queued or running requests must settle before a new estimate appears.

Moving the cursor does not start another estimate. Typing replaces any waiting estimate. Drafts larger than 1 MiB show an unavailable preview. This does not truncate the draft or bypass checks on submission. Wait for the current estimate before relying on the panel. An estimate grants no permission.

- `~… next` estimates input, not cost. The panel separates wire bytes and ordinary tokens from provider usage. Component counts use separate boundaries; do not add them. Cached tokens still occupy space. Last-turn totals count all accepted steps against turn budgets, not the context limit.
- `context ?` on default `gpt-6.2-sol` means no verified encoding. Estimated mode can still act on local pressure. Verified only needs both encoding and capacity. Manual preview still works. Opaque records add uncertainty. Tokenizer unavailable → no reduction; dispatch stops if an input limit needs checking. [Model evidence and limits](context.md).
- Verified only reserves 16,384 reply tokens and 8,192 safety tokens from known effective capacity. At 90% of remaining input, try to reach 75%. The app checks each model step. Off stops automatic reduction, not verified size checks. Execution budgets do not increase capacity.

### Change context settings

Open `/context settings` or press F5 in Settings. The slash command starts at **This session**. When you switch sections inside Settings, the scope stays the same. Each field inherits independently. A failed session switch keeps the current session's overrides.

Up/Down selects a field. Right cycles a choice or edits a number. Type digits; Backspace corrects them. Left inherits one field. Ctrl-R resets this section at this scope. Press Ctrl-S, check limits and inherited values, then confirm with Ctrl-Y. Esc cancels. If a save conflicts, refresh saved preferences before trying again. Context edits do not change execution permissions or usage. A turn uses its starting policy.

**Estimated** is the default. On GPT-6.2 Sol and GPT-6.3 Astra, it uses local token counts and the catalog window minus reserves to decide when to try reducing. That estimate cannot block a send. The provider can still refuse. With unknown capacity, choose Local or compact manually. Verified limits still apply even with Auto set to Off.

To enforce your own limit, select Local and enter a local input ceiling (for example, 30,000). `local ~` uses ordinary o200k_base tokens for request JSON plus framing allowances. The ceiling is the final input budget. Reply and safety reserves are not subtracted again. A known comparable provider budget still caps it. Local percentages are **not** provider occupancy or a fit guarantee.

| Field | Allowed values |
| --- | --- |
| Auto / Local input tokens | Estimated, Verified only, Off, Local / unset or 1–1,000,000; required for Local |
| Trigger / target | 1–100% each; target below trigger |
| Reply / safety | 1–250,000 tokens each; combined below known effective capacity |
| Recent turns | 1–1,000 closed turns (default 3). Try 1 if large recent reads block progress |
| Old results / Above bytes | References (default) or Preserve all / 1–16,777,216 bytes; strictly above 2,048 by default |

**Before using an existing session:** older binaries cannot read a session after its first checkpoint, including an automatic one. Keep a protected backup if you need to go back. Compaction does not delete local data. Tool results, user input and usage remain in the session file.

In a long turn, the app keeps the latest batch of tool results together. Once another batch finishes, earlier successful results can become references. A failed check keeps its output without protecting a separate successful read. Messages, failed calls and uncertain effects stay intact. Recent turns protects closed turns from new reductions. It doesn't undo references already made during a turn.

Open `/context` to check why Auto is off or why a request is too large. **Preview only** predicts savings. **Applied** reports the last saved reduction for the current view, even after restart. The numbers estimate input tokens, not charges. Older checkpoints have no savings figure. If most of the request is text, references won't help. Shorten the prompt or start a new conversation.

Use `/compact` on a saved, idle session. Preview is local and free of provider requests. Esc cancels the preview. Enter applies the proposed view. R restores the original view. If the worker is busy, try the change again when idle. Esc closes the inspector without stopping other work. While the panel says **APPLYING CONTEXT**, Esc or Ctrl-C requests Stop. Wait for the result, then press Esc to return to the editor. Apply again after restoring to rebuild. A no-op writes nothing. The panel lists the closed prefix and reduced tool batches separately. Event numbers start at zero. A batch can remain reduced even if its turn later failed or was cancelled. Old successful tool output can become a reference. Check originals with Ctrl-O before relying on omitted details. Assistant messages stay byte-for-byte intact, including repeated lines. No model writes summaries.

### Include one recorded result

Suppose a test failed and a later successful inspection showed the value you need. The file has since changed. To use the recorded output in either app:

1. Type your follow-up. Press Ctrl-K, then I. You can also press I in `/context` or `/compact`. With a draft, Ctrl-K then C opens the compact preview without clearing it.
2. Use Left and Right to browse one omission at a time. At the end, extra Right presses do nothing. One Left returns to the last result. I returns to the first. Empty and end rows cannot include a result. Check the zero-based event number, byte length, call and recorded excerpt. Long fields show up to 96 bytes. Ctrl-O still expands transcript details outside the panel.
3. Check **With result** for the estimated whole request including your draft. If it is too large, Enter won't apply it. Press Esc to close without changing the draft or cursor.
4. Press Enter to include that event for the next turn. Check the result, then press Esc to return to your draft. Extra Enter presses in the panel never submit or queue it. A successful choice replaces any earlier selection. A failed or stopped change leaves the previous view intact. Ctrl-K then U clears the selection. Press Esc after the result.
5. After signing in or changing accounts, select again. Use `/continue` and confirm sharing separately if needed. When ready, press Enter in the editor to submit. Review edits as usual.

Inspection and selection work signed out. They don't send a request, run a tool or read the source file again.

The selection lasts through that submission's model steps and retries. A failed, stopped or rejected send also consumes it. Later turns use the saved view again. Switching, reopening, forking or restoring the full view does not carry a selection forward. Changed rules, settings or history can invalidate it. Review again before sending. For another manual reduction, undo the selection first.

To keep originals on the next request, set Off **before** restoring. Off alone keeps a compatible saved view. R on a reduced view appends a restore for all models in this session. R on an original view does nothing. Preserve all bypasses reductions. Changing protected turns or minimum bytes excludes incompatible checkpoints. Returning to old settings can reactivate a matching view. If originals exceed a limit, shorten input, review compaction or use `/new`.

Local size rejection before dispatch → prompt not sent. Provider context refusal → prompt already submitted. In either case, if no model step succeeded, use `/restore` to edit the oldest available prompt for this session. Existing typing stays intact. Recovery is in memory. Check the text and press Enter to submit it yourself. Failed prompt-only turns stay in local history, not future requests. After tool work, inspect effects before continuing. No automatic retry or whole-task recovery then. See [When saving fails](#when-saving-fails) for storage recovery. Review a changed preview before applying again.

## Choose the model

`/model` lists the models that the server offers to your account, each with the reasoning efforts that it accepts. Choose one with Up, Down and Enter, or click it in the desktop app. The effort stays the same if the new model accepts it. Otherwise the model uses its own default.

To skip the list, type the name. The effort is optional:

```text
/model gpt-6.2-sol high
```

magi-code refuses a name or an effort that is not in the list. If it cannot get the list, for example without a network, it uses your choice and tells you that the choice is not checked. The choice is saved.

Each conversation remembers its model and reasoning effort across restarts. A new conversation takes the last pair you chose, or `gpt-6.2-sol` with default effort on first use. Even before you send a draft, changes in another window won't switch your model. Opening or sending from an older session doesn't change the default. Changing only the effort sets the default to **that session's model** with the new effort.

Model and effort commands wait for the current turn to finish. Choosing a model or effort saves even an empty session. On the first Open of an older session without a choice, magi-code saves the current default in its journal. Inspecting it leaves the file alone. Older binaries can't read the new `Selected` records.

If another window changed only the starting default, magi-code rejects your first stale choice and refreshes its copy of the settings. Choose the model or effort again in the same conversation. You don't need to send, reopen or discard a draft. Another intervening change can cause another conflict. For other settings conflicts, check `settings.json` and reopen before retrying.

If settings contain an empty model name, correct the name or remove the `model` field before opening a legacy session. If the session saved but the default didn't, the footer shows the session choice. `/save` retries journal storage only.

### Claude subscription is unavailable

The Claude subscription route is unavailable in both apps until the separate
live check in [#32](https://github.com/magimetal/magi-code-blood/issues/32) is
approved and passes. A saved Claude route can be recognized, but cannot send.
Installing or signing in to a CLI does not enable it. Magi does not sign in to
Claude or switch a Claude account for you.

If the app refused a startup prompt from a saved Claude route, use `/restore`
in the original session before quitting. This brings the unsent text back to
the editor, one prompt at a time. Save a copy of the draft before switching.
To send elsewhere, explicitly select Codex or OpenAI-compatible in **Provider**,
confirm the change, and use `/new` as the old desk directs. You do not need to
restart the app. Check the destination and billing label, then submit the
text yourself. Old history stays local. Changing the route does
not replay the prompt or fall back to API-key billing. Magi does not change
subscription or usage-credit settings.

Stop cancels the active turn, including a pending review. It cannot undo a
completed action. In the offline Claude fixture, Stop also cancels generation
or retry wait. Accepted partial reply text may stay in the transcript as
**Partial response (not sent back)**. It is not future provider history.
If the offline fixture detects a changed account, it refuses new sends and
blocks any edit still awaiting approval. In the same process, `/new` leaves
Claude unavailable. Use `/restore` to recover the unsent prompt from its
originating session. The fixture needs a restart and an explicit fresh prompt
to send under the new account. It does not replay the old session or switch
billing routes. The fixture has no provider billing and does not establish
live account or billing behavior.

### Use an OpenAI-compatible endpoint

Open **Provider** settings with `/provider` in either app. Select OpenAI-compatible and enter the API base (including `/v1` when the server uses it) and the exact served model ID. There is no model discovery. Review the destination, key source, and billing notice before confirming. Saving does not contact the server. Use `/new` to switch routes; the old session stays local. A server's charges are not included in a Codex subscription.

Plain HTTP is supported only at literal IPv4 `127.0.0.1` and cannot carry a key. Use `127.0.0.1` instead of `localhost`. Remote endpoints require HTTPS, a DNS name, global IPv4 addresses, and a valid certificate for that name. Magi does not follow redirects. It does not reuse Codex sign-in or private response data on this route.

#### vLLM setup (documented, not tested here)

With vLLM v0.36.0 and the model already available, use the built-in chat template and Hermes parser documented by vLLM for the Qwen2.5 family:

~~~sh
vllm serve Qwen/Qwen2.5-7B-Instruct --host 127.0.0.1 --port 8000 --enable-auto-tool-choice --tool-call-parser hermes
~~~

Use `http://127.0.0.1:8000/v1`, exact model `Qwen/Qwen2.5-7B-Instruct` (unless you set a different served name), and no key. Try a small task that reads a file, proposes an edit, runs a check, and reports the result. The guarded fixture exercised this sequence in both apps. No live vLLM run was performed; model revision, tool interoperability, and observed context limits are unverified.

#### Protocol and limits

Magi posts to `/chat/completions`. It sends system, user, and assistant text and pairs tool results with their assistant call by ID. It requests one streamed choice and exposes one tool, `code_mode`. A text reply must end with `stop`; a tool reply must end with `tool_calls` and contain one supported call. Both require `[DONE]`. Unsupported or incomplete replies do not dispatch tools. Missing usage is shown as not reported. The context window and tokenizer are unknown; this route does not estimate or compact context.

Limits: 4 MiB request, 64 KiB headers, 16 MiB reply body, 1 MiB per SSE line, 4 MiB per decoded event, and 64 KiB for assembled tool arguments. Connect, response headers, and idle reads have 10 s, 120 s, and 300 s limits respectively, subject to Stop and the turn budget. No automatic retries.

The offline harness logs an allowlisted excerpt of the synthetic request: model `Fixture/Case-Sensitive`, `stream: true`, `n: 1`, `parallel_tool_calls: false`, the fixture user message, and the `code_mode` tool name. It omits project-specific instructions and the schema. This is fixture evidence, not a vLLM capture.

### OpenAI-compatible key references

In **Provider** settings (`/provider`), enter the optional **key variable name**, not its value. Leave it blank if the server does not need a key. Magi saves only the name. It sends a key only to the configured verified HTTPS endpoint, never to Codex or plain HTTP on `127.0.0.1`.

Magi checks the process environment, then `.env` in the app home (honoring `MAGI_CODE_BLOOD_HOME`), then `.env` in the session's project directory. The last nonempty value wins. **A project can replace your key.** Check the source shown in the provider review. Magi does not search parent directories. A missing file or an empty value does not override another source. An unreadable or invalid file, or an unset configured name, blocks the request.

The files must be regular files of at most 64 KiB. Use `NAME=value`, optionally preceded by `export `. Blank lines, comments, single quotes and double quotes are supported; no variable expansion or command execution. Magi reads only the named variable. These files cannot change the endpoint, model or any other setting, and their contents are not exported. If the key or its source changes, use `/new`. A lookup error on a session with a pinned key also requires `/new`. Keys and their hashes are not saved to sessions; after restarting, use a new session for a keyed route.

For keys of at least 16 bytes, Magi checks replies for an exact key echo and discards the reply if it finds one. It briefly holds back the end of streamed text to catch echoes split across chunks. Shorter keys, including placeholders such as `EMPTY`, are not checked.

Keep `.env` out of Git and set the app home file to mode 600. File tools ask for approval before each `.env` read. Approved content can be saved in the session and sent again. An approved Direct shell command can still read `.env` files and inherits environment variables.

## Choose Codex speed

F4 Execution shows the global preference and the current model's route. Changing execution scope doesn't change speed. Use the commands below at the prompt.

Standard is the default. In either app, type `/fast on` or `/ultrafast on` while idle. Faster processing may use more allowance or credits. The choice applies across projects and sessions and survives restart. It doesn't change the model, reasoning effort, conversation or tools.

- `/fast` and `/ultrafast` toggle the named mode. Choosing one replaces the other. Repeating on keeps the same setting.
- `/fast off` or `/ultrafast off` restores Standard, even offline.
- `/fast status` and `/ultrafast status` show the preference, the tier this model will request and the last relevant accepted report. Status works during a turn. A change requested while busy won't run later.

Fast uses the account's advertised Fast ID. If the catalog omits tier information, GPT versions from 5.4 can request `priority`. Ultrafast requires the exact advertised ID `ultrafast`. For example, “Ultrafast→Std” means this model will use Standard. Switch back to an eligible model to use Ultrafast again.

A question mark means the app still needs the model list. While speed is pending, `/context` shows measured usage and effective limits with their sources. The next input estimate stays unknown and compaction is unavailable until the app checks the route. Open `/model` or send a prompt to check. Typing, status and local compaction don't fetch the list. If an old sign-in lacks a login ID, use `/login` again. If Codex refuses a tier, check account access or turn speed off and resend manually. The app won't silently retry on another tier.

A matching report confirms the requested ID. A different explicit ID appears as reported. A missing report, `default` or `auto` leaves routing unconfirmed. Only the provider controls access, billing and actual speed.

## Change reasoning effort

`/effort` opens a picker for the current model's supported reasoning levels. The current setting is highlighted. Choose with Up, Down and Enter, or click a level in the desktop app. Choose `default` to let the model use its own default.

You can also type `/effort high` to set a supported level directly, or `/effort default` to clear the override. The change is saved and takes effect after the running turn without switching models.

## Sessions

Use **Ctrl-B** with a draft in the editor, or enter `/sessions`. Up and Down select a row. Right goes to older entries, Left to newer ones and R refreshes from the newest page. Each page covers 50 filenames in reverse order. The time in a generated ID is the creation time. **Modified** is the journal's file modification time, not necessarily the last exchange. Repair and compaction can change it.

- **I** reads the highlighted conversation locally, even while signed out. Check the full directory and journal path, especially for similar titles. Use Up, Down, Page Up and Page Down to scroll. Esc goes back. Reading doesn't switch projects, repair the file or run recorded commands. A busy journal needs the other writer to release it first.
- **Enter** on a list row (or a desktop click) opens it in its original directory. Opening can discard an incomplete last line or record an interrupted turn. If the file changed, refresh and check it again.
- **F** while reading previews a fork, starting with the latest eligible turn. Left and Right select earlier or later completed turns. Check the turn number, directory and parent ID. Ctrl-Y creates and opens the copy; Esc cancels. It includes the local history through that turn, not later turns or compaction choices. It starts with the model and effort in effect at the end of the selected turn. If the journal has no choice by then, the fork uses the current default. Changing either in the fork leaves the parent alone. **Both sessions use the files as they are now.** This does not restore files, create a Git branch or copy permissions. Use `/continue` before deliberately sending history from the child.
- **N** while reading previews `/new`. Check the displayed launch directory, which may differ from the one you inspected. Ctrl-Y starts empty without sending anything. Esc cancels. This works without a completed turn.
- **D** while reading previews deletion. Esc cancels. Ctrl-Y removes **only that local JSONL file**, without a trash copy or undo. This isn't secure erasure. The lock file, project files, recovery copies, settings, credentials and independent conversations stay in place. Switch away from the active session first. Resolve unsaved events and use `/restore` in the originating session for text still waiting there. Another running app can't see your unsent queue.

A session normally appears after its first saved prompt. A `(no words)` opening can be the way back to unsent prompts before quitting. The opening, model and effort survive restart. The unsent text does not. The picker samples the first 16 KiB, so a long prompt may show as `(long entry)`. Files without a readable matching opening may not appear.

If an old turn reused a tool ID, read its recorded results with I. Separate calls keep their own results. Overlapping calls show unassigned results in recorded order. The app won't repair or continue unsafe history. You can still fork at a safe earlier turn or use N. For damaged records, keep the original and use `/new`.

While a session opens or `/new` starts, you can edit your draft. Enter keeps it in place. Check the directory and press Enter again after the switch. If the switch fails, choose another session or press Ctrl-S to confirm the directory still on screen. Confirmation never sends the draft.

### When saving fails

The turn stops. Check the transcript for unsaved results and rejected prompts. New prompts and session changes wait for your decision:

- When the app offers a retry, use `/save` or press Ctrl-S outside settings. This retries storage without running tools or contacting the model. Use `/restore` to edit the oldest rejected prompt, then check the destination before sending.
- If the app cannot verify the journal after a failed opening write and refuses retries, use `/restore` and copy the prompt before `/abandon`.
- Use `/abandon` to discard unsaved events and start fresh. This cannot undo file changes or commands. The saved part of the previous session stays on disk.
- Stop work and resolve save failures before quitting. Closing the window or terminal can bypass the prompt. The worker tries to save once more and reports failure on standard error with a nonzero exit status. A crash or forced exit can lose unsaved data.

After interruption, check files and commands before repeating work. A step records a request, not its outcome. A missing result can mean a change already happened.

Saving does not confirm a failed switch. If both actions are necessary, press Ctrl-S to save, check the directory after saving, then press Ctrl-S to confirm. Enter sends the draft.

When a cancelled or failed turn ends with only your prompt, the text stays in the local transcript. It does not go into later requests. Submit it again if you still want it to run. Completed tool results remain in the journal. The provider may see references instead of bulky successes.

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

Open `/settings` to edit **Additional skill directories**. Enter adds a line. Enter one absolute or `~/` path per line, including paths with spaces or Unicode. Delete a line to remove a directory, or use Ctrl-R to clear the list. Ctrl-K discards your draft and restores the last list this window received. It does not reread the file. If a save fails, copy your unsaved paths first. When Settings says “Directories changed”, the worker has already refreshed the list and Ctrl-K loads that version. Otherwise, check `settings.json` and restart to load the latest saved list before adding your paths again. These directories are global. Save with Ctrl-S (or Command-S or the Save button on desktop). Esc discards unsaved edits; an empty list removes the extra roots. A submitted save runs in the engine's command queue and applies to subsequent turns.

## Execution controls

### Allow edits in one project and keep shell approval

1. Press **Ctrl-,** over your draft, or enter `/settings` at an empty prompt.
2. Choose **F2 Permissions**, then **This project** (Ctrl-L once). Check the project path.
3. Choose **Ctrl-E Allow edits · ask for shell**. This previews the Workspace preset, including the restrictions on outside files. Look for **Allow** on Create files and File edits and **Ask** on Shell commands.
4. Press **Ctrl-S** (Command-S also works on desktop). Check the pending rules, especially any session overrides. **Ctrl-Y** confirms. **Esc** cancels without saving. You return to the same draft and cursor.

### Navigate and review

Use F1 Skills, F2 Permissions, F3 Budgets, F4 Execution, F5 Context or F6 Provider. Tab moves to the next section. You can also click a section, scope, row or action. Up/Down selects a row. Right edits, Left removes one override and Ctrl-R previews a section reset. Use Page Up/Down or the wheel if the page doesn't fit. For scoped controls, **Save** opens a review and **Confirm** applies it. Holding Save won't confirm. Opening Settings cancels any pending history-sharing question. Press Ctrl-P again outside Settings to ask for sharing. A submitted save waits for the worker. Ctrl-K discards pending edits and keeps Settings open.

**Active** and **Source** describe the current value. **Pending** shows what you want to set. When you remove an override, the arrow points to the value and source that would take over. A masked value is stored at the selected scope but a higher-priority rule wins. For example, removing a project restriction may allow shell commands without approval after restart even while This session still asks. Check the warning beside Confirm. Ctrl-L cycles **This session → This project → Global**, in order of priority. **Default** is built in. Save or discard manual changes before changing section or scope. A named preset can be previewed at another scope before saving.

Controls are independent. Left removes one override. Ctrl-R clears this section at this scope only. Review inherited access before confirming a reset. Session changes and grants expire on departure or restart; reopening the current ID keeps them. Global and trusted project changes go only to application settings. Project keys include resolved path, device and file identity. Project files cannot grant permissions. A stale save fails. Reopen settings after restarting to retry. New turns and destination changes refresh saved preferences. A changed permission or execution policy rejects the first stale prompt: check /permissions and /execution, then /restore. Other windows’ budget edits apply next turn. Invalid or unreadable files block turns and saves: correct or restore settings first. Missing fields in legacy settings inherit defaults. Back up settings and journals before upgrading; older binaries do not understand new outcomes or coordinate writers.

### Execution

Both apps start with Direct + Supervised unless your settings override it. Ordinary project reads need no prompt. Writes and shell commands ask. `Direct!` uses host privileges. Check the workspace and effective mode with `/execution status`. Preview `/execution isolated` or `/execution direct`, check the scope, then press Ctrl-S and Ctrl-Y. Right toggles. Left or `/execution reset` inherits and can restore host access.

**Isolated is a preview, not a build environment.** There is no guest or import step. An approved preview shell can change the checkout immediately, including files that influence the next prompt. Do not switch to Direct to work around missing isolation. Check the effective mode after installation or rollback. The current default still gives host access.

Isolated requires a dedicated local project separate from the installed binary and application data. Full Access removes most prompts, not OS restrictions. `.env` reads still ask. File tools stay in the project. Shell can write across it, read runtime files and inspect metadata. No network or fork: use builtins or `exec /bin/cat src`, not pipelines. HOME and TMPDIR point into the project. Unavailable means no operations, not Direct. See [limits and troubleshooting](isolation.md).

### Permissions

For a shortcut in a project you trust, enter `/permissions workspace`. **Workspace** names a preset: allow ordinary project reads and edits, ask before shell commands, deny outside and protected files. Check the resolved project, then choose:

- **Ctrl-W · Save project** saves the preset for this directory across restarts.
- **Ctrl-U · Save session** applies it until you leave the session.
- **Esc** cancels the preview. Neither opening the project nor completing the command grants access.

Session overrides still win. Look at the effective rule and source. To remove the saved project choice, open `/permissions`, press Ctrl-L for This project, then Ctrl-R. Check inherited rules (possibly Full Access), Ctrl-S, then Ctrl-Y. This does not change Direct or Isolated execution. Approved Direct commands run with your privileges and can bypass file rules.

Use `/permissions <name>` or Ctrl-P to preview a preset. Custom starts with current values. Up/Down selects a rule, Right cycles values. `/permissions reset` previews removal. Elevated access shows `!` in status. Shell can bypass all file controls, even with just one approval.

| Name | Read | Create | Modify | Outside read | Outside write | Shell | App data |
|---|---|---|---|---|---|---|---|
| readonly | Allow | Deny | Deny | Deny | Deny | Deny | Deny |
| supervised (default) | Allow | Ask | Ask | Deny | Deny | Ask | Deny |
| workspace | Allow | Allow | Allow | Deny | Deny | Ask | Deny |
| full | Allow | Allow | Allow | Allow | Allow | Allow | Ask |
| custom | Editable | Editable | Editable | Editable | Editable | Editable | Ask or Deny |

App data adds a second gate. Deny always wins. Direct mutations inside the application store are refused, even in Full Access, to protect settings, credentials, locks and journals. Paths require existing parents. Linked components, multiply linked files and ambiguous paths are refused. Writes to existing files count as modifications. Replacement requires a readable original of at most 16 MiB. It writes in place and attempts rollback on error. This is not atomic. If completion is unknown, inspect the file before retrying. The policy governs model host requests, not startup discovery of project instructions or skills. Use trusted skill roots.

Magi asks before each Code Mode read of a file named `.env`, ignoring ASCII case,
in Direct and Isolated modes. This applies even in Full Access. Denials and app data
rules still apply. The file may hold keys. If you approve, the script can send its
contents to the active model. Magi can save those contents as a normal tool result
and send them again with later requests in this session. Approval cannot be remembered
or skipped by an existing grant. Names such as `.env.local` are not covered. An approved
shell command can still read the file.

At a review, Up/Down pages through the quoted directory and complete target or command. Newlines show as `\n`. Ctrl-R then Ctrl-Y allows once. Esc denies. Ctrl-C stops. Only an ordinary workspace read can be remembered (Ctrl-R then Ctrl-G, up to 16 exact paths in this session). This lets scripts return future contents of that path. In Permissions, Ctrl-N cycles grants and Ctrl-X revokes all grants. Permission edits invalidate pending approvals. Never approve a command you do not trust. Review outcomes distinguish Denied, Cancelled, Timed out, Session change, Permission invalidated and Interface disconnected.

### Budgets

Open `/budgets` or the Budgets tab in Settings. By default a turn can keep working without a token, time or file mutation cap. Reviews wait for you. Stop still interrupts a turn, including a pending review.

**No limit** with **Default** means no explicit cap applies. If This session inherits 2,000,000 input tokens from This project, select This project and press Left. Check the pending source before Ctrl-S and Ctrl-Y. A Global limit may still apply. Saved numbers still count, even if they match a former default.

Up/Down selects a field. Type digits to replace its value; Right starts an empty field. Use Backspace to correct input. Only positive decimal integers in range are valid. Blank input, zero, leading zeros, overflow and invalid text do not apply. Edits take effect next turn, not during the current one.

| Limit | Default | Maximum |
|---|---:|---:|
| Turn ms | No limit | 86,400,000 |
| Model steps | 200 | 10,000 |
| Requests per script | 100 | 10,000 |
| Shell ms | No limit | 86,400,000 |
| File mutations | No limit | 10,000 |
| Input tokens | No limit | 1,000,000,000 |
| Output tokens | No limit | 1,000,000,000 |
| Approval ms | Wait for decision | 86,400,000 |

Input and output add up over all accepted replies in a turn. Seven requests at 302,561 input tokens each use 2,117,927 tokens, even if most came from cache. Cached input already counts once. At or above an explicit limit, the app records the reply but skips its tools. A reply can overshoot. Failed attempts without accepted usage do not count. Context checks still apply to every request.

Retries share a model step. Each script starts a new request count, including denied and malformed attempts. File mutations count on dispatch, even when they fail. The app cannot count changes made by shell commands.

A turn deadline includes retries, backoff, reviews and operations. An approval timeout starts afresh for each decision. Whichever expires first stops work without granting access. Shell time includes failed and timed-out commands but excludes approval waits. Each command still has its own timeout (120 seconds by default, at most 3,600 seconds). A script can handle a command timeout and continue if the turn and shell budgets allow it.

## Files

| Path | Content |
| --- | --- |
| `~/.magi-code-blood/auth.json` | Private sign-in tokens or pending refresh state |
| `~/.magi-code-blood/settings.json` | Starting model and effort, speed, skills, global and workspace execution controls |
| `~/.magi-code-blood/sessions/*.jsonl` | One file for each session, including its model and effort |

Set `MAGI_CODE_BLOOD_HOME` to use another directory. Sessions contain prompts, scripts, results and usage in plain text. Compaction leaves local originals in place. Unsent drafts, rejected text that never entered a turn, live review patches and sharing consent stay in memory. A prompt already saved before a provider refusal remains on disk. New `ToolStep` events retain operation and target class, not file names, bodies or shell text. `ToolOutcome` adds call ID, ordinal, status and elapsed milliseconds excluding approval. Nonzero shell exits are failures, not proof of no effects. Missing completion means unknown. Legacy steps can still contain paths and commands. Reopening never repeats an operation. Do not share journals as redacted logs. An unsaved intent blocks dispatch. A failed outcome append blocks later actions but preserves the known result for storage recovery.

For example, to find file reads across saved sessions:

```sh
grep -F '"ToolStep"' ~/.magi-code-blood/sessions/*.jsonl | grep -F '"tool":"read"'
```

### Claude fixture scratch files

Claude fixtures use the `claude-inputs-v1/` directory under their disposable
application state home. A forced exit can leave private host instructions,
settings and MCP inventory there. Startup can reclaim a recognized stale slot
only when it can lock the slot and prove that the registered process group is
gone. It leaves uncertain entries in place. If all 32 slots are occupied, the
fixture refuses generation without evicting a slot or changing routes. Restart
the fixture first to reclaim stale slots it can verify. Shipped apps do not
sweep fixture slots.

If the root is still full, reboot. Before starting any Magi instance, you can remove that exact
scratch directory. Do not remove the state home or any session files.

## Remove the gap above the blood

A terminal can keep empty space around its text. In Ghostty, this setting lets the blood reach the top of the window:

```text
window-padding-color = extend
```

It applies to every program that you run in Ghostty.
