# Transcript review · M15

## What changed

On 4e341bd the script returned normally but its command failed. A twelve-row card led with **[ok]** and buried **[Failed]** under the script. At 55 columns the failure scrolled out of view. The short result had no Ctrl-O hint. At 40×12 the end marker advertised inclusion, clipped the way back and allowed the cursor to move past the end. A review could lose Next. The model list put “in use” after the effort list, where it could disappear.

[Settings](settings-review.md) puts the value first. Here the value is the recorded outcome. The second line gives the call number and action. The script’s return is evidence about the script alone. The same distinction matters for the selected model versus the highlighted row. Bone carries the text, lighter Ash keeps secondary information readable, and crimson marks focus and trouble. The terminal keeps its half-block drips. Desktop keeps the wall, larger headings and hover states. At short heights it gives some bottom padding and heading size back to the transcript.

## Approval gestures on Blood 0.0.26

Two automated checks reproduced unintended approvals on bf1553c. Neither changed the look of a button. Check the **decision and grant**, not just the highlighted row.

| Sequence | Before | Expected after cancellation |
| --- | --- | --- |
| Terminal, 120×40. In the guarded read review, press Remember at column 27, row 23. Drag to 1,1 and release. | The press granted a session read. | No grant. Ctrl-R still arms this request. Ctrl-G grants the read, and revocation removes it. |
| Desktop, 980×720. Press Allow once. Deliver resize and release together over the button. | The review reported a sent decision. | Still awaiting review. A fresh click works. Repeat with Remember, blur, and a resize that settles before release. Ctrl-C must still stop. |

Re-review at 71e079b found three more cases:

- Queue a click or just a press before a second desktop proposal replaces the first at the same coordinates. Neither Allow once nor Remember should reach the second request. A fresh click after presentation should reach it exactly once. The headless tests check the engine's answer, including when the queue spans polls.
- At 40×12, replace 1,500 lines with a 54,000-byte file. The page indicator wraps. Allow once accepts column 13, row 9, not the empty cell above it (one-based). Compare every cell with the rendered hit map, including clipped rows.
- At Remember in the terminal, press the primary button, release the secondary button there, then release the primary. The review must stay open. Only a fresh primary click grants the read. Revoke and repeat the read: this time approve with Ctrl-R then Ctrl-G. Check both results and the journal.

Run `./dev test packages/tui packages/desktop -k 'M15 '`, `./dev test packages/tui packages/desktop -k PR102` and `./dev ui grant`. These checks do not replace the [independent device pass](#parallel-distribution-work). For that pass, use only supported [guarded reviews](development.md#interactive-frontend-verification) for decisions. Record any sequence the fixture doesn't offer as blocked.

### Desktop input queued across proposals

On f4d2a44, the desktop could arm a replacement request before its input marker arrived. It could also lose that marker or ignore a fresh click in the same poll. These headless tests use two read proposals at the same coordinates and check the second request's engine answer for both **Allow once** and **Remember**.

| Generated sequence | Before | Retest |
| --- | --- | --- |
| Queue 80 scroll events and Ctrl-R, with or without Ctrl-Y or Ctrl-G. Replace the proposal before polling. | The second proposal received the decision or stayed armed for a later key. | No answer, even after a fresh decision key alone. A fresh Ctrl-R and decision work. Ctrl-C still stops immediately. |
| After presentation, append 254 text events and a release. Drain nine turns. | The release evicted the marker. The review ignored subsequent clicks. | The review stays closed to approval until a replacement marker arrives. The next click works. |
| Queue a click immediately behind the marker. Also try a press before the marker and release after it. | A fresh click needed a second attempt. | The first complete fresh click works. A press spanning the boundary does not. |

The marker belongs to one presentation. The desktop posts it after drawing and can retry once on the next poll. New input while waiting renews that bounded allowance. No timer, elapsed time or poll count enables approval. Button handlers stay registered so the press can be checked in event order.

Run `./dev test packages/desktop -k 'PR102 fence'` and `./dev test packages/desktop packages/tui -k PR102 --release --guard`. The five new tests and four earlier PR102 tests passed. The guarded `./dev ui review` journey recorded zero ticks, wakes and draws during paused review on both adapters. Physical input remains open under #52.

## PR #99 review fixes

The first version lost a click’s target when a later result grew to 36 rows. The shared viewport now uses the clicked block if normal reflow would hide it. The desktop test also clicks Show details, commits 界 and resizes to 950×710 in one event batch. The stale click is cancelled and the draft reads `draft界`. These captures use the same temporary setup as the gallery, with candidate application sources e9c4d33. The anchor pair sends a synthetic details action to Stage. The adapter tests separately exercise routed clicks.

| Reproduction | Terminal | Desktop |
| --- | --- | --- |
| First failure above a long second result | ![Selected failure at 55×20](images/transcript/after/t-anchor-55.png) | ![Selected failure at 550×640](images/transcript/after/d-anchor-550.png) |
| Python files and two literal spaces before testing | ![Literal text at 40×20](images/transcript/after/t-literal-40.png) | ![Literal text at 420×300](images/transcript/after/d-literal-420.png) |

[67-column activity and route](images/transcript/after/t-literal-67.png). The guarded combined journey checks the active and idle phases through the last row of the resized prompt, then the full 120-column footer. A read-only return with the shell object shape stays raw. The expanded examples below label decoded values as script data.

In the two-omission session below, start at the first result. Press Right three times, Left three times, then Right. Check **result 2 · event 15** with pauses and in a burst. A shared test varies reply delivery at every key and checks the inclusion ordinal on deliberate Enter. The guarded journey checks the real event, rejection at its configured budget and the original inclusion workflow.

## Matched captures

Synthetic Stage inputs on main (4e341bd) and the original candidate application sources (e8a322f). The expanded examples were refreshed at e9c4d33. Separate temporary capture builds seeded the same events and draft, set the initial size and held each state for a frame. The end state uses each version’s own boundary text. The terminal images render captured PTY cells in Menlo with pyte and Pillow. Desktop images are native window captures at the stated point sizes. These illustrate layout, not timing, disk effects, real approvals or physical input. The capture hooks are not in either launcher. The guarded journeys separately test interaction.

### Terminal

| State | Before | After |
| --- | --- | --- |
| Mixed, progress and literal code · 120×40 | ![Mixed, progress and literal code before](images/transcript/before/t-compact-120.png) | ![Mixed, progress and literal code after](images/transcript/after/t-compact-120.png) |
| Expanded, at the call · 120×40 | ![Expanded, at the call before](images/transcript/before/t-expanded-120.png) | ![Expanded, at the call after](images/transcript/after/t-expanded-120.png) |
| Two more routine calls · 120×40 | ![Two more routine calls before](images/transcript/before/t-routine-120.png) | ![Two more routine calls after](images/transcript/after/t-routine-120.png) |
| Running · 120×40 | ![Running before](images/transcript/before/t-running-120.png) | ![Running after](images/transcript/after/t-running-120.png) |
| Review · 120×40 | ![Review before](images/transcript/before/t-review-120.png) | ![Review after](images/transcript/after/t-review-120.png) |
| Uncertain edit and cancellation · 120×40 | ![Uncertain edit and cancellation before](images/transcript/before/t-unknown-120.png) | ![Uncertain edit and cancellation after](images/transcript/after/t-unknown-120.png) |
| Model · 120×40 | ![Model before](images/transcript/before/t-model-120.png) | ![Model after](images/transcript/after/t-model-120.png) |
| Compact · 55×20 | ![Compact before](images/transcript/before/t-compact-55.png) | ![Compact after](images/transcript/after/t-compact-55.png) |
| Uncertain edit · 40×20 | ![Uncertain edit before](images/transcript/before/t-unknown-40.png) | ![Uncertain edit after](images/transcript/after/t-unknown-40.png) |
| Model · 40×20 | ![Model before](images/transcript/before/t-model-40.png) | ![Model after](images/transcript/after/t-model-40.png) |
| Review · 40×12 | ![Review before](images/transcript/before/t-review-40.png) | ![Review after](images/transcript/after/t-review-40.png) |
| Last result · 40×12 | ![Last result before](images/transcript/before/t-last-40.png) | ![Last result after](images/transcript/after/t-last-40.png) |
| End · 40×12 | ![End before](images/transcript/before/t-end-40.png) | ![End after](images/transcript/after/t-end-40.png) |

### Desktop

| State | Before | After |
| --- | --- | --- |
| Mixed, progress and literal code · 980×720 | ![Mixed, progress and literal code before](images/transcript/before/d-compact-980.png) | ![Mixed, progress and literal code after](images/transcript/after/d-compact-980.png) |
| Expanded, at the call · 980×720 | ![Expanded, at the call before](images/transcript/before/d-expanded-980.png) | ![Expanded, at the call after](images/transcript/after/d-expanded-980.png) |
| Two more routine calls · 980×720 | ![Two more routine calls before](images/transcript/before/d-routine-980.png) | ![Two more routine calls after](images/transcript/after/d-routine-980.png) |
| Running · 980×720 | ![Running before](images/transcript/before/d-running-980.png) | ![Running after](images/transcript/after/d-running-980.png) |
| Review · 980×720 | ![Review before](images/transcript/before/d-review-980.png) | ![Review after](images/transcript/after/d-review-980.png) |
| Uncertain edit and cancellation · 980×720 | ![Uncertain edit and cancellation before](images/transcript/before/d-unknown-980.png) | ![Uncertain edit and cancellation after](images/transcript/after/d-unknown-980.png) |
| Model · 980×720 | ![Model before](images/transcript/before/d-model-980.png) | ![Model after](images/transcript/after/d-model-980.png) |
| Compact · 550×640 | ![Compact before](images/transcript/before/d-compact-550.png) | ![Compact after](images/transcript/after/d-compact-550.png) |
| Uncertain edit · 420×300 | ![Uncertain edit before](images/transcript/before/d-unknown-420.png) | ![Uncertain edit after](images/transcript/after/d-unknown-420.png) |
| Model · 420×300 | ![Model before](images/transcript/before/d-model-420.png) | ![Model after](images/transcript/after/d-model-420.png) |
| Review · 420×260 | ![Review before](images/transcript/before/d-review-420.png) | ![Review after](images/transcript/after/d-review-420.png) |
| Last result · 420×260 | ![Last result before](images/transcript/before/d-last-420.png) | ![Last result after](images/transcript/after/d-last-420.png) |
| End · 420×260 | ![End before](images/transcript/before/d-end-420.png) | ![End after](images/transcript/after/d-end-420.png) |

## Integrated release replay on Blood 0.0.26

Frozen launchers at `9c619e99ad70c4332cab8d3221aaa709a895ddaa`, with the [signed-out sessions below](#parallel-distribution-work). These captures use generated input, not physical devices. The terminal images render PTY cells with pyte, Menlo and Pillow. The first five use truecolor. The last uses the 256-color palette. Desktop captures show the native window at one pixel per point. The comparison used text, OCR and pixel samples, not a human assessment of legibility.

| State | Terminal | Desktop |
| --- | --- | --- |
| Mixed | [120×40](images/transcript/integrated/t-ordinary.png) | [980×720](images/transcript/integrated/d-ordinary.png) |
| Ctrl-O | [120×40](images/transcript/integrated/t-expanded.png) | [980×720](images/transcript/integrated/d-expanded.png) |
| Collapsed after resize | [55×20](images/transcript/integrated/t-narrow.png) | [550×640](images/transcript/integrated/d-narrow.png) |
| At the tail | [40×12](images/transcript/integrated/t-minimum.png) | [420×260](images/transcript/integrated/d-minimum.png) |
| Invalid Skills path | [40×12](images/transcript/integrated/t-skills.png) | [420×260](images/transcript/integrated/d-skills.png) |
| Last omitted result | [40×12](images/transcript/integrated/t-last.png) | [420×260](images/transcript/integrated/d-last.png) |

Compared with the [staged examples](#matched-captures), the releases show a local-history warning and a signed-out footer. The model is GPT-5.5 high rather than GPT-5.4 high Fast. The 120-column footer shows 302561 input, 99% cached and 76551 session output. At 55 columns the model and effort survive the shorter status. The truecolor terminal background matches Night. In 256 colors it maps to `#080808`. The desktop background sample stayed at `#0e0507`.

The failure and three reads fit together at both ordinary and narrow widths. Expanding shows code 1, the literal stars and the separate script return. At the minimum sizes the warning pushes the collapsed card above the tail. Page Up in the terminal reveals it without moving the caret. After canceling Settings, typing at the original caret produced `pla界n` in the terminal and `plaxn` on desktop. Both short Skills editors kept the invalid path, warning and actions.

After terminal compaction, desktop reopened the same local checkpoint. Right ×3, Left returned to result 2, event 15 in both apps. The earlier staged image used a different event number. Reopening the mixed session back in the terminal left its journal byte-identical. This tests local replay, not a handoff of authenticated work. Use the [foreground fixture](development.md#foreground-approvals-and-stop) separately for grants, actual decisions and Stop. It does not transfer its session between apps.

## Post-merge verification · 0b0d653

**Generated input only.** The [#103 merge](https://github.com/magimetal/magi-code-blood/commit/0b0d653d795eef8cda3f40a62479c0d078d530fd) was tested in a separate worktree with fresh frozen builds of both releases and the guarded fixture. Blood 0.0.26, magi_tokenizer 0.2.0, macOS 27.0.1 (26A434), Mac17,8, Apple M5 Pro. The built-in display ran at 2056×1329 pt with 2× backing. The terminal ran in a foreground PTY without a human operator. Cua Driver 0.34.0 targeted native windows by PID.

### Signed-out releases

Repeating the [six comparisons above](#integrated-release-replay-on-blood-0026) reproduced the mixed outcome, literal output, minimum-size scrolling, invalid path warning and bounded navigation. After local compaction in the terminal, desktop reopened the checkpoint. Right ×3 then Left returned to result 2, event 15. Reopening the mixed session back in the terminal left its journal unchanged.

In the [Settings walkthrough](settings-review.md#walkthrough), both apps saved Workspace for `ember` only. Shell commands still required approval. After restart, **This session** inherited **Allow** for file edits from the project. The other project still showed **Ask**. Cancelling the reset left the settings bytes unchanged.

Opening the interrupted synthetic journal showed one completed write and one unknown edit. Both releases kept the recovery warning visible before expansion, recorded a failed script return and one interrupted turn end, and left the project files alone.

| Collapsed recovery · terminal 120×40 | Desktop 980×720 |
| --- | --- |
| ![Unknown edit and hidden-copy guidance in the terminal](images/transcript/integrated/t-recovery.png) | ![Unknown edit and hidden-copy guidance on desktop](images/transcript/integrated/d-recovery.png) |

### Guarded foreground runs

Both [six-prompt journeys](development.md#foreground-approvals-and-stop) exited successfully. Terminal drag-out and resize left Remember pending. Repeated unarmed Ctrl-Y did not approve the replacement edit. The runner checked seven proposals and grants 0 → 1 → 0.

| Prompt | Tool outcome | Turn end | Observed effect |
| --- | --- | --- | --- |
| read | Completed | Done | Read old, remembered the grant, then revoked it |
| again | Completed | Done | Fresh review, read old once |
| deny | Denied | Done | src remained old |
| edit | Completed | Done | src became new |
| hold | Cancelled | Cancelled | Shell group gone at Stop, no late file |
| plan | No tool | Done | Fresh Return sent the preserved draft |

The desktop runs verified the printed fixture PID before input. During the eight-second command, after entering `plan`, the sequence was Show details → Ctrl-comma → Ctrl-C → resize from 980×720 to 950×710. The [full sequence](images/transcript/integrated/d-stop-full.png), [no click](images/transcript/integrated/d-stop-noclick.png) and [no resize](images/transcript/integrated/d-stop-noresize.png) all passed. The runner checked the exact draft and caret 4 on every delivered frame from Settings through prompt return. Terminal attributes matched after exit.

Some earlier attempts missed the Stop window or lost the target window. Aborting the outer controller left fixture processes that required separate cleanup. Those attempts do not count as passes. OCR could not reliably distinguish the final character after wheel → 界. The [physical review](#parallel-distribution-work) still needs real IME, held gestures, focus, scrolling, legibility and terminal restoration. The guarded sessions were independent. Authenticated handoff and live-provider behavior remain unverified.

## Parallel distribution work

The independent physical-input reviewer owns [#52](https://github.com/magimetal/magi-code-blood/issues/52). Use the exact head in the handoff and a separate worktree. Do not sign in. Run these commands from the repository root with the head in HEAD_SHA. Choose one app per launch. Run the sample command again for a clean pair of sessions.

~~~sh
review=$(mktemp -d)
git worktree add --detach "$review/src" "$HEAD_SHA"
cd "$review/src"
blood pkg fetch
git diff --exit-code HEAD -- package.lock
./dev build tui
./dev build desktop
sample=$(python3 -B scripts/seed-transcript.py)
app="$PWD/dist/magi-code-blood"
# Or: app="$PWD/dist/magi-code-blood-desktop"
(cd "$sample/ember" && env -i PATH=/usr/bin:/bin TERM=xterm-256color HOME="$sample/home" MAGI_CODE_BLOOD_HOME="$sample/state" "$app")
~~~

1. Press Ctrl-B and open **Check the route**. Type `plan` and move the caret left. Find the failed command before expanding. Try Ctrl-O and the details line. Check the command, exit 1, raw text and literal stars. Scroll above the tail. Resize, drag out, change focus and compose Unicode. Collapse and type at the original caret.
2. Open **run test**. Type a draft. Ctrl-K then C previews compaction. Wait for the preview and press Enter once to apply locally. Esc returns to the draft. Ctrl-K then I opens the two omissions. Press Right three times and Left once. Expect result 2, event 15. Repeat quickly. Try Enter on the end marker. Return to the first with I, include once, try held Return, exit with Esc and undo with Ctrl-K then U. Never submit the draft in this signed-out example.
3. Repeat at the narrow sizes above. Recheck [Settings](settings-review.md#physical-follow-up--52), including project-only edits with shell Ask, restart, session override removal, warning and reset cancellation. Use the [guarded window](development.md#interactive-frontend-verification) for actual review decisions. Do not transfer its login to either release. Record blocked device or handoff cases separately.
4. Report exact SHA, OS, device, scaling, dimensions, screenshots, input sequence, expected and actual focus, bytes and journal. Coordinate fixes in app, tui and desktop with the PR author. Retest the affected steps on the integrated build. The generated captures above are not a physical pass.

## Local measurements

Review recheck at e9c4d33: one guarded 200-turn, 1,024-event stream per adapter returned 15,312 bytes. Terminal / desktop edit to frame: 0.383 / 3.202 ms. Total layout: 1.180 / 1.214 ms. Daily queued dispatch: 52.832 / 21.327 ms. Quiet, watched and panel five-second intervals had zero ticks, wakes or draws. These are smoke observations. The paired results below are from the earlier candidate.

Apple M5 Pro, macOS 27.0.1 arm64. Blood 0.0.25, tokenizer 0.2.0, unchanged lock and grants, existing caches, frozen release builds. No concurrent builds. Main 4e341bd45beab59467230d15ff68159bb56aa9a1 versus e8a322fa11ead7011cfdf036d56e966efde2926f. Later documentation and seed script do not affect the binaries. [M14 protocol and clock limits](development.md#m14-closeout-replay). Terminal is a 120×40 PTY and desktop is a headless 980×720 paint proxy. No physical latency claims.

Four alternating pairs per adapter with `python3 -B scripts/probe-frontend.py --stream 1024 --processes 4 "$BASE" .`. All returned 15,312 bytes from 200 turns and 1,024 deltas. Values are minimum / median / maximum in milliseconds unless noted.

| Stream | Terminal main | Terminal PR | Desktop main | Desktop PR |
| --- | --- | --- | --- | --- |
| Edit to frame | 0.247 / 0.3 / 0.369 | 0.217 / 0.29 / 0.387 | 1.586 / 2.462 / 2.721 | 1.416 / 2.191 / 4.046 |
| First answer | 0.224 / 0.255 / 0.351 | 0.233 / 0.252 / 0.33 | 0.228 / 0.274 / 0.343 | 0.214 / 0.267 / 0.324 |
| Total layout | 0.408 / 0.813 / 1.381 | 0.523 / 0.598 / 1.088 | 1.104 / 1.54 / 2.01 | 1.06 / 1.306 / 2.04 |
| Draws | 112 / 114.0 / 118 | 113 / 120.0 / 131 | 145 / 146.0 / 147 | 142 / 144.5 / 145 |
| Final | 284.829 / 288.197 / 289.585 | 284.253 / 286.744 / 292.304 | 279.761 / 288.972 / 294.347 | 289.587 / 290.389 / 295.046 |
| Process CPU | 116.663 / 124.543 / 138.641 | 116.188 / 120.992 / 127.389 | 201.089 / 221.983 / 230.642 | 201.778 / 211.893 / 231.934 |
| Peak KiB | 46016 / 46136.0 / 46224 | 45776 / 46040.0 / 46080 | 77312 / 77400.0 / 77472 | 77376 / 77488.0 / 77536 |

The one-off closeout stream had terminal layout 0.523 → 1.248 ms and desktop 1.571 → 1.559 ms. The paired series above did not reproduce a consistent increase. The desktop edit maximum rose to 4.046 ms. In the idle fixture’s separate active input burst the draw median was 0.024 → 0.049 ms terminal (4 → 3 draws), 0.0056 → 0.0063 ms desktop (29 each). Small samples, different frame counts and system load preclude a speed claim.

Three fresh daily and three phases runs per side, daily first, then phases first, then daily first. Each phase run verified the retry, six accepted replies, seven attempts and Done / Cancelled / Done. Queued dispatch measures Return through handler receipt, including Stop. Same units and column order.

| Interval | Terminal main | Terminal PR | Desktop main | Desktop PR |
| --- | --- | --- | --- | --- |
| Daily dispatch | 3.11 / 3.22 / 3.72 | 4.01 / 53.56 / 53.60 | 22.87 / 37.16 / 44.21 | 18.16 / 23.16 / 35.78 |
| Phases dispatch | 4.76 / 51.91 / 53.24 | 6.32 / 10.43 / 13.72 | 17.36 / 24.32 / 56.74 | 25.09 / 27.24 / 54.78 |
| Phases third Enter to admission | 2.92 / 49.88 / 51.06 | 4.68 / 8.79 / 8.79 | 14.24 / 21.92 / 54.62 | 22.07 / 25.36 / 52.97 |

The daily terminal median warrants a closer look. Six extra alternating terminal pairs gave main 4.85, 5.20, 54.02, 3.03, 52.12, 52.12 ms and PR 54.13, 4.81, 51.64, 3.63, 54.49, 52.33 ms. Every slow sample tracked the Stop interval within 0.1 ms. Both builds hit the same two timing bands, also seen in [M14](frontend-measurements.md#queued-dispatch-and-shutdown-recheck). The frequency difference remains uncertain. No worker or timer change.

Pressure exit and reopen passed once per side, 26.13 → 0.99 ms terminal and 23.86 → 28.86 ms desktop. Quiet, watched and open-panel five-second intervals after settling had zero draws, ticks and wakes on both builds. CPU deltas were 0–0.01 s. Watched RSS in KiB: terminal main 45,440 flat, PR 45,392 flat. Desktop main 72,928 flat, PR 72,960 → 72,944. Authority watches continued. No failed timing trials or exclusions in these series.
