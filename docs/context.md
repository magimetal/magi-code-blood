# Context policy and release measurements

Experimental. See [controls and recovery](usage.md#inspect-and-reduce-context). No provider calibration or accuracy claim. No live provider traffic in these tests.

## What the estimate means

One Codex request projection feeds the existing serializer. The input includes current instructions and enabled skill metadata, one code_mode schema, user and assistant messages, raw provider items, calls and results, plus any proposed draft. A failed prompt-only turn is local history, not a new instruction. Thoughts, tool progress, outcomes, usage and checkpoints are not provider input. Account credentials and transport headers are outside the body.

Ordinary o200k_base tokens cover the entire uncompressed JSON body, not the provider's internal representation. The estimate adds 256 tokens plus 16 per item and 512 per raw item for uncertain framing. These are policy margins, not measured overhead or an upper bound. Opaque input is explicitly uncertain; keep it byte-for-byte. Component counts are independent diagnostics. Only accepted provider usage charges Meter; cached input is part of reported input, not a second charge or a discount against capacity.

### Scheduling pressure

In Estimated mode, a Codex model with a catalog window but no verified encoding uses a separate scheduling heuristic. Only for this count, the app counts a recognized reasoning item's JSON with an empty `encrypted_content` field and adds one token per 32 encoded bytes, rounded up, instead of counting that string as ordinary text and adding the 512-token opaque margin. The item envelope, summary and other fields still count. Unrecognized or ambiguous raw items keep the full count and margin. The actual request and its full-wire estimate are unchanged. The inspector lists scheduling pressure separately. It is neither model occupancy nor verified capacity, and it never refuses a request. Local still uses the full wire plus allowances for its explicit ceiling. Manual review, restore, and the mapped and Verified only policies keep their existing basis.

### Evidence (policy revision 5)

Audit: 2026-12-28, ChatGPT subscription through Codex Responses only. The policy revision binds the estimate and evidence to previews and apply decisions. The scheduling heuristic does not establish a new model encoding or capacity.

The [Codex catalog](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/models-manager/models.json) gives nominal context_window. Codex [defaults to 95%](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/protocol/src/openai_models.rs#L410-L412) and [computes usable context](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/protocol/src/openai_models.rs#L621-L625) once. For gpt-6.2-sol use 500000, not max_context_window 872000 or the [public API](https://developers.openai.com/api/docs/models/gpt-6.2-sol) window 1050000. These are not interchangeable routes or an account-specific guarantee. Discovery reads slug, visibility and reasoning levels, not authoritative capacity or tokenizer metadata. It cannot expand this list.

| Exact IDs | Nominal → effective | Encoding |
| --- | ---: | --- |
| gpt-5.5, gpt-5.6-sol, gpt-5.6-luna, gpt-5.6-terra | 272000 → 258400 | o200k_base |
| gpt-6.2-sol, gpt-6.1-sol, gpt-6.1-terra | 500000 → 475000 | unknown |
| gpt-6.3-astra, gpt-6.2-astra, gpt-6-astra, gpt-6-sol, gpt-6-luna | 272000 → 258400 | unknown |
| gpt-4o, gpt-5 | unknown | o200k_base |
| all others | unknown | unknown |

[Official tiktoken mapping](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken/model.py#L6-L38) and [lookup](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken/model.py#L88-L106) resolve the four catalog GPT-5 IDs via its published gpt-5 rule, not individual literal entries. No runtime prefix matching here. No verified GPT-6 encoding. A vocabulary being available does not prove a model uses it.

To repeat the audit, check out the revisions linked above. In codex-rs/models-manager/models.json compare each literal slug and context_window. Check effective_context_window_percent overrides before applying the protocol default. The three additional catalog slugs are outside this app's capacity allowlist: gpt-daybreak-blue-latest and codex-auto-review (272000 nominal), gpt-daybreak-red-latest (372000). The app treats both facts as unknown for those names. In tiktoken/model.py check literal entries before the prefix table. gpt-4o and gpt-5 are literal mappings without pinned route limits. Keep the app lookup exact. Update the table, Window revision and boundary tests together after review.

For `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra`, [the tokenizer findings](https://github.com/magimetal/magi-tokenizer/blob/2639b568feac4fc8a46ac62d315b0c5e5d5a79a9/docs/gpt-6-estimates.md) recommend ordinary `o200k_base` for local estimates. [magi_tokenizer blood-v0.2.1](https://github.com/magimetal/magi-tokenizer/releases/tag/blood-v0.2.1) closed [tokenizer #34](https://github.com/magimetal/magi-tokenizer/issues/34) with tests and guidance. The runtime did not change.

Upstream compared [eight synthetic inputs](https://github.com/magimetal/magi-tokenizer/blob/2639b568feac4fc8a46ac62d315b0c5e5d5a79a9/examples/blood/main_tests.blood) with [OpenAI's GPT-6.x tokenizer worker](https://developers.openai.com/api/docs/tokenizer) and Python tiktoken 0.14.0. The cases cover code, escaped JSON, whitespace including CRLF, CJK, Unicode composition, emoji and literal special-token spellings. We reran all eight with the then-pinned 0.2.0 using both `Tokenizer.new()` and explicit `.O200kBase`. Every ordinary ID, count and decoded byte matched.

The public selector groups models by family. Ordinary IDs cannot distinguish [base from Harmony](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken_ext/openai_public.py#L95-L141) because they share ranks and a split pattern. The vectors provide no independent subscription usage samples.

[LiteLLM](https://github.com/BerriAI/litellm/blob/4a4cab0f7208aea1fc55b2d0c9475962a42af02a/litellm/litellm_core_utils/token_counter.py#L1743-L1760) and [TiktokenSharp](https://github.com/aiqinxuancai/TiktokenSharp/blob/cae309ccee8905e36501f5178f92688dcf0d42f4/TiktokenSharp/Services/EncodingManager.cs#L57) use a fallback. The [31-text comparison](https://github.com/williamliu-ai/token-count-compare/blob/c66f57da4ba4f9980d3002a30a448fa6fac8e143/README.md) did not test 6.2 or 6.3. These checks cannot verify special tokens, service framing or a subscription mapping. [OpenCode](https://github.com/anomalyco/opencode/blob/a8fe768419b218adf18861efc1f11dd5c4de6dad/packages/core/src/session/compaction.ts#L1241-L1271) and [Pi](https://github.com/earendil-works/pi/blob/d5c6ac060b2949b62a0ff274da7e27fb10ed0cbb/packages/coding-agent/src/core/compaction/compaction.ts#L192-L265) estimate additions after measured usage. The scheduling estimate instead recounts the next view and does not depend on usage from a previous request.

Estimated (default) can schedule a reduction when only catalog capacity is known. Subtract reserves from effective capacity for this scheduling calculation only. No known capacity means no such trigger. Verified only needs both values for automatic reduction. Off still checks known comparable limits. With either value unknown, manual review works. Local explicitly uses the reference estimate against a user-specified input ceiling, not a provider denominator. The ceiling already represents usable input. Clamp it to verified usable input when both values are known. Never subtract reserves twice. Tokenizer failure blocks reduction and dispatch under an enforced limit. [Ranges, scope and reset](usage.md#change-context-settings).

## Ownership and invalidation

Blood 0.0.30 resolves [magi_tokenizer 0.2.2 at the merged revision](https://github.com/magimetal/magi-tokenizer/tree/3281bdba2a21580d37fbffaef1dbadf6e342efda/blood) without aliases, capability grants, scripts or FFI. The tokenizer code and tables are unchanged from `blood-v0.2.0`. In the offline `context-probe`, all 21 synthetic requests had matching wire byte lengths and ordinary-token counts on `5ede9ab` (Blood 0.0.29) and `3281bdb` (Blood 0.0.30). Apache-2.0; see upstream LICENSE and NOTICE.

One scoped actor owns borrowed vocabulary tables. One job and result slot, one engine producer. Count cache stores at most 2048 BLAKE3 hex keys and counts; clear on capacity. Reuse immutable byte counts only under the same tokenizer. Split long strings at scanner-piece boundaries around 8192 bytes; leave long pieces intact. Warm edits replace the final user text suffix and request trailer from a fixed word/punctuation boundary, not independent BPE sums. History is not scanned per frame. At or above trigger use the full planner again.

Stage rejects stale session or revision results. Edits replace a single pending preview. Commands invalidate the warm prefix. Identity includes workspace, settings, model, effort, controls revision, effective policy, instructions, skill metadata, history length and schema. The engine is the sole writer. It polls settings and rules every two seconds while watching a draft or panel. No periodic count for an idle empty editor. An in-progress count can delay engine commands, not keyboard input or drawing. Dispatch rebuilds the projection at each step with the turn's controls and instructions.

One preview can run and one can wait. The pending slot owns at most 1 MiB of draft text and has one queued notification. A new command invalidates the pending slot. If the notification crosses that command, it moves behind it. The engine checks generation after each paired count. It never abandons a reply. It checks workspace, settings, backend and instructions again before publishing an estimate. A full signal channel delays optional delivery until a monitor wake. No per-edit task or second production vocabulary. Stop and review decisions retain their direct paths.

Revoke and skill-directory save invalidate the displayed estimate at command submission. The next preview watches the unchanged draft even when the save conflicts. Unsolicited grant updates do not start a preview. A persistent workspace or settings failure produces one unavailable result per relevant change. The two-second checks continue. Failed delivery clears the suppression key for retry.

Stop cancels a mandatory plan at a count boundary. The worker finishes its current count and the engine receives that reply before it checks cancellation. A draft edit can supersede an optional preview, not a mandatory plan. Cancellation, obsolete work and tokenizer failure have different outcomes. The winner still requires a full count before use. If that recount fails or disagrees, the planner discards the candidate. Without an enforced limit or a pinned result, dispatch can continue with the last acknowledged view.

The digest cache holds at most 147,456 payload bytes (64-byte hex key plus eight-byte count per entry). This excludes allocator overhead, the vocabulary, owned history, working requests and editor. Automatic search counts the whole wire body and allowances for each candidate. Only the original and final choice need component diagnostics. Manual reduction still uses full counts. A single projection or tokenizer call cannot yield midway. These limits do not bound elapsed time. See [frontend measurements](frontend-measurements.md).

Executor guidance appears once after the working directory, before project rules and skills. Effective rules resolve Session → Workspace → Global → Default, individually. Direct reports host authority, shell approval and file restrictions. Eligible Isolated reports workspace scope, independent shell writes, limited reads, no fork, pipelines or network and discarded stderr. Full Access cannot relax OS limits. Denied shell → file-only advice. Unavailable Isolated → no host actions. Guidance is not enforcement or evidence of verification.

Backend eligibility participates in warm cache keys and compact tickets even without settings changes. A stale manual ticket cannot publish. Dispatch validates authority while retaining the turn instruction snapshot and byte-identical retries. Review text and navigation add no request bytes. Run `INTEGRITY_FIXTURE=isolated dist/integrity guidance-probe` for full serialized body deltas (wire bytes, ordinary tokens with the probe encoding, not billing).

## Claude subscription fixture input

This offline-only route keeps Magi's input ceilings of 202,000 tokens by default and 1,000,000 for eligible explicit `[1m]` models. Aliases use the default ceiling. These ceilings are separate from the byte limits in the [relay and launcher](development.md#claude-subscription-fixtures).

No public tokenizer is verified for these Claude models. The fixture uses local ordinary `o200k_base` counts from the pinned `magi_tokenizer`. It adds 25% rounded up, 1,024 fixed tokens, and 16 per message or system content block. This is chosen headroom for encoding and framing differences, not a measured error, a provider count, or an upper bound. Independent UTF-8 slices of up to 8 KiB can change merges at their boundaries and let the worker check Stop even in one long piece.

Before each generation, the fixture counts the projected messages, including new tool results, plus the system text and tool schema. Display-only text stays in the journal and does not count. The projected system text already includes the fixed `<Critical-Rules>` directive that the original Magi-Code adds through `CLAUDE_CLI_PROMPT`, without its Markdown backticks. The real CLI's built-in prompt is not known to the projection. Before contacting the upstream, the relay counts the restored JSON body, including any system text, reminders, and tool text supplied by the CLI in that body. Transport retries reuse the checked body. A missing estimate blocks the request.

## Long tasks: local references or provider summaries? (#118)

**Use local references.** The two requests we most needed to rescue were already too big to submit for a summary under the same limit. The local change let both proceed without a second model, a billing decision or a new recovery path. It cannot compress conversation text, arguments, or small or failed results. A session can still fill up when no eligible results remain, even in a tool-heavy task with most bulky results already replaced. See [#160](https://github.com/magimetal/magi-code-blood/issues/160).

### Reproduction and comparison

On macOS with Blood 0.0.27 at efac0e5, we ran the synthetic history in `test_context_mixed` through the release integrity actor. Seven turns, four reads of 4,000 copies of `bulk 🩸 `, a short check after each read, then three brief exchanges. Manual preview gave 164,722 → 5,373 wire bytes and 65,160 → 1,292 ordinary tokens. Changing just four `ok` flags to false kept all 164,722 bytes and 65,160 tokens. Local at 50,000 refused the next input with zero connections. After the change both previews fall below 2,000 ordinary tokens. Automatic dispatch omits the first **two** reads, keeps the four checks and appends one checkpoint. The fixture checks the actual outgoing JSON. Absolute counts vary with project path.

Run `./dev test packages/app/comparison_tests.blood --release --show-output`. Before choosing we projected the same synthetic histories and follow-ups with the original turn rule, per-result substitution and canned continuation responses. The repeatable test now uses the retained legacy rule and production projection for local cuts. No tools or network. One tokenizer, fixed rules, default model. Each cell shows **wire bytes / adjusted estimate** for the next request. These are maximum cuts, independent of automatic timing. The last column counts ordinary source tokens for one additional summary request including a brief instruction, before allowances or output. That request excludes the unsent follow-up.

| Follow-up | Original | Old rule | Local | Simulated summary | Extra input |
| --- | ---: | ---: | ---: | ---: | ---: |
| Identify last failure, mixed | 163987 / 65746 | unchanged | 4614 / 1870 | 1539 / 646 | 64994 |
| Continue five reads in one turn, use last | 202138 / 80949 | unchanged | 42763 / 17073 | 1407 / 599 | 80546 |
| Keep R7 after three large turns | 197452 / 79064 | unchanged | unchanged, or 67765 / 27126 with Recent 1 | 1529 / 642 | 78600 |
| Keep R7 after long prose | 379607 / 42681 | unchanged | unchanged | 1529 / 642 | 42377 |
| Same, more prose | 496607 / 55681 | unchanged | unchanged | 1529 / 642 | 55377 |
| Short task | 1617 / 684 | unchanged | unchanged | 1529 / 642 | 380 |
| Oversized new instruction | 256573 / 51675 | unchanged | unchanged | 256485 / 51633 | 380 |
| Use old diagnostic after file change | 103395 / 41477 | 4014 / 1598 | 4014 / 1598 | 1547 / 645 | 40853 |
| Same pressure, need only R7 | 103387 / 41474 | 4014 / 1598 | 4014 / 1598 | 1529 / 642 | 40850 |

**Simulated task quality.** Require the exact fact in the serialized input and every necessary request to fit 50,000. This tests prerequisites, not model accuracy. All views retained the required fact except the reduced diagnostic case. No credit for guessing or editing from the changed file. Local inclusion recovered it at 28,866 / 11,570. See the [actual fixture edit](#one-turn-exception). Local passes mixed and active where baseline blocks. Three recent turns need Recent 1. Both prose cases retain the pin, but only the first fits. A summary could help there *before* overflow. The longer prose, mixed, active and three-read sources already exceed the budget. Nothing rescues the oversized draft. Short needs no work. The canned summary loses the diagnostic, not a measured provider failure rate.

**Timing and simulated cost.** Example single release run, microseconds for projection and whole-body count (summary includes counting its source, not generation). Mixed baseline/local/summary: 295/20/298, active 355/78/380, shorter prose 509/494/530, short 4/4/7. These are not planner or network latency. Local adds zero requests. Assume one uncached summary call, serial latency and separate input/output charges. For the shorter prose, even an illustrative 500 output tokens means 42,377 extra input plus 500 output before the smaller follow-up. At illustrative rates of $1/M input and $5/M output that is about $0.045 extra, not a subscription price. No provider timing, cache hit or billing was measured. Either change can break prefix reuse. A cache hit might reduce cost, not required space.

### Timing and implementation choice

At a 50,000 Local ceiling, 90/75 waits until 45,000 then aims for 37,500. Trying 80/75 instead acts at 40,000. It saves a read on the R7 control (41,474 → 31,505) but drops the diagnostic on the matched task (41,477 → 31,505). Neither trigger changes the mixed or active rescue or solves prose with local references. Keep 90/75 and three closed turns for continuity and compatible defaults. Use Recent 1 for the three-read case. Default Estimated uses the same percentages, e.g. soft triggers of 405,381 for Sol and 210,441 for Astra. No new encoding evidence or enforced GPT-6 limit. Explicit Verified only, Off, Local and retention choices take precedence. #43 and #44 still need independent evidence.

Rust's [scheduler](https://github.com/magimetal/magi-code/blob/75690ca6650fa5183cd02f055e52e47b60bd8340/src/agent/runner/auto_compaction.rs) uses 80% of the **maximum**, not our post-reserve input. It checks persistence, cancellation and recovery at settled boundaries and rechecks continuation fit. Its [summary path](https://github.com/magimetal/magi-code/blob/75690ca6650fa5183cd02f055e52e47b60bd8340/src/compaction.rs) attempts a compatible cached prefix, rejects tool calls and can fall back to structured replay. Attempts need separate accounting. A minimal Blood version could replace the cut search with one same-route text-only request and append the summary over a validated prefix, retaining later events. No archive rotation, model override or invented “continue” needed. But it still needs consent and cost controls, a tool-free stream, interruption and refusal handling, summary validity checks, protected effects, recovery of details and tests for every failure before publication. Local reuses the planner, controls, journal and inspector. It adds settled ranges and a scheduling mode but removes the all-or-nothing mixed-turn rule for new points. The synthetic prose gain alone doesn't justify maintaining both.

Recheck with `./dev native https test_context`, `./dev ui compaction --frontend both` and `./dev ui --run-only selective --frontend both` on the same interactive build. The long-turn journey checks outgoing results, journal and two offline restarts. **Rollback:** set Off, then use `/compact` and R when originals fit, or choose Preserve all. To return to an older binary use a protected pre-upgrade copy and compatible settings. Do not truncate the journal or resend accepted work. Newer events remain in the newer journal.

## Reduction and durability

Verified usable input = effective capacity minus reply and safety reserves. Defaults: 258400 − 16384 − 8192 = 233824, trigger 210441 (90% rounded down), target 175368 (75%). At trigger, try reducing closed turns alone first. If that reaches the target, search up to eight completed turn boundaries to retain more history. Otherwise try reducing the live batch without advancing the closed prefix, then combine the two if still above target. On a tie between live-only and combined, keep the current prefix. Manual review compares all three without the target search.

A reference can cost more than a tiny result. If no candidate fits the enforced limit, both paths try up to eight preceding closed cuts, with and without new live omissions, before refusing. Neither search goes back before the acknowledged cut. Recount each candidate and require fewer bytes and over 32 full-wire estimate tokens saved. The search does not guarantee a fit or the target.

For catalog-only Estimated mode, a candidate that reaches the target can publish immediately. If the candidate stays above target, wait until it saves at least the trigger-to-target difference in scheduling tokens. At or above scheduling room (catalog effective window minus reserves), require one quarter of that difference, rounded up. This lets useful savings through at higher pressure without writing a checkpoint on every small improvement. It does not change manual compaction or configured limits, and the user may still review smaller cuts with `/compact`.

Keep the three newest closed turns out of new cuts by default. In the active turn keep the latest tool batch. Only after all calls have returned can a later batch make an earlier one eligible. Add or extend a live range only when it omits another result. Require ordered call/result pairs. Keep IDs, user and assistant text (including all repetitions), opaque input, failed and uncertain work. References replace only eligible successful results above the byte threshold. Each recorded step of that call must have a Completed outcome. Other calls in the same turn can fail independently. References identify the original event and byte count, not all dependencies. Preserve all bypasses reduction. No summary model, tool or extra provider request. A provider context refusal ends the turn. Only before accepted work can /restore retrieve that submitted prompt for editing. No automatic replay.

Read checkpoints newest first. Validate session, prefix length, model for reductions, cut boundaries and BLAKE3 of typed JSON events with newlines. Ignore v1 summarize=true. Accept other v1 reductions only for the original retention defaults and recomputed eligible cut. A v1 zero cut restores across models. V2 binds the prefix digest to cut, protected turns and minimum bytes. V1 and v2 keep the old whole-turn failure rule: an explicit unsuccessful outcome prevents reduction, but an absent outcome alone does not. New reductions require a Completed outcome for each recorded step. New v3 points also bind the estimated tokens saved by that publication and any earlier tool batches reduced during live work. Each range starts at a turn start and ends just after a settled result before a later call. A closed prefix absorbs a batch only if its turn ended Done. Cancelled and failed turns keep their acknowledged batch ranges even inside a later prefix. Their remaining results stay intact. The panel reads savings from the validated point, never from a preview. The digest covers neither a selection nor a draft. Changing protected turns or minimum bytes excludes incompatible views, not the original events. Stale or unsupported points fall back to earlier valid history. Invalid committed JSON remains a journal error. The digest does not authenticate history.

Manual tickets bind history, disk settings, session context, control revision and instructions. Preview, apply and send compute the same revision from the cached and current shared settings. Changes to new-session defaults alone do not change it. Send checks authority separately. Revalidate before publication. One acknowledged checkpoint at most per step. Failed append follows pending repair; no model or tool work during repair. Older binaries cannot read the checkpoint event. Compaction never deletes original data.

### One-turn exception

Context changes, including Undo, reserve an idle worker before Stage enters the confirmation screen. If the worker is busy, the action does not queue and Esc closes the inspector without stopping other work. After admission, Stage keeps the panel open until the worker acknowledges the session and operation and the user closes the result with Esc. It discards early submits instead of replaying them. A skipped operation during a switch also receives an acknowledgement. A new session ignores old replies.

The worker pages through eligible returns using the projection's typed predicate. Only the selected event index and an input fingerprint live on the desk. The ticket also binds the reviewed ordinal, current selection and draft. Apply resolves the occurrence again and plans the actual draft. Manual reduction and full restore must fit too. At send the worker consumes the exception, checks the original prefix and pins the occurrence through search and every model step. Each replan validates the selection against the view at turn start. A new v3 checkpoint can make a legacy result visible by default without invalidating the selection. A stale or unfit choice cannot silently drop the event. Automatic v3 checkpoints record the closed-turn cut, retained batch ranges and estimated savings. They never store the one-turn selection. Compatible cuts survive evidence revisions. V3 savings are historical estimates, not inputs to the next plan. Forks strip checkpoints and start without a selection or sharing permission.

Run `./dev native https test_context_selective` and `./dev ui selective --frontend both`. On Apple silicon, Blood 0.0.25, the local HTTPS fixture used the same project, thread, model (gpt-5.5), draft and journal prefix. Each branch started with an unchanged edit target. The path in instructions varies between runs, so absolute token counts can vary.

| Captured first request | Bytes | Ordinary | Adjusted | Edit |
| --- | ---: | ---: | ---: | --- |
| Reduced | 6428 | 1362 | 2402 | No |
| Event 10 | 11791 | 3335 | 4375 | Once |
| Full | 40428 | 10503 | 11543 | Once |

The failed test stayed intact. Only event 10 supplied the old diagnostic after the file changed. The selective body kept event 15 as a reference. Replacing just the two references in sequence reproduced each next body byte for byte, including raw JSON and repeated IDs. The selective edit cost 1973 more estimated tokens than reduced and saved 7168 versus full (62%). That saving and the successful edit justify a single exception in this case. The fixture does not establish general task success. It also checks a post-edit retry, one tool outcome, two accepted usages and the following reduced request.

## Offline calibration

**0 independent samples** and 0 independent exclusions. Accuracy remains unknown. No authorized accepted subscription pairs were available. The [API counter](https://developers.openai.com/api/docs/guides/token-counting) is another route. Generic provider errors have no established cause. Keep the margins until independent data and a held-out comparison support a change.

Run `./dev test packages/app/calibration_tests.blood --show-output`. Five synthetic rows scored across separate groups: a high-cache hand example, coding, large Unicode plus raw input, compacted and selective. Six exclusions: one partial attempt, two mismatches, one missing input and both duplicate completions. The hand example has 10000 input including 9900 cached. Ordinary 9600 and adjusted 10112 give signed errors −400 and +112, absolute errors 400 and 112, worst undercounts 400 and 0. These single-row medians test arithmetic only.

The test harness fingerprints and recounts the winning projection before pairing it with the sent request. The measurement, sent body and accepted response must agree on request ID, attempt number and body fingerprint. Separate regression controls check equal-length substitutions and retries with identical bytes but different attempt numbers. These controls do not contribute to the five example rows.

Each group prints the sample count, median signed and absolute errors, worst undercount and three false-yes/false-no/comparable triples for trigger, target and oversize. These compare hypothetical decisions against reported input, not provider refusals. Unknown room scores no decisions. Off checks only applicable fit. Local uses its own ceiling. Usage for the winning Plan.cost never scores an unsent Plan.before.

For a future authorized run, pair each request at the source. Use a unique synthetic request ID, attempt number and a transient fingerprint of the exact uncompressed Request.body(). Capture completion and optional input and cached fields before reply conversion can default them to zero. Reject incomplete attempts, mismatches and ambiguous duplicates. Do not substitute a journal Used event, cumulative turn totals or output. Verify the winning projection against that body. Use a separate source label in the test evaluator. Export only sanitized measurements and provenance grouped by route, model, policy, tokenizer revision, shape and view. Do not retain fingerprints, payloads or account details.

## Reproduce

Apple M5 Pro, arm64 macOS 27.0.1, Blood 0.0.22 (609f4152), release builds. Commands in [development](development.md#context-verification). Synthetic data only. Timings in milliseconds, median / maximum, not percentiles or service guarantees.

Final source c632342. Five context-probe processes, each with 2, 40 and 200 closed turns, one 4500-byte Unicode result and decision per turn. Edit one digit in a 40000-byte draft and the last result. Stderr columns: turns, iteration, tokenizer init, projection plus serialization, full unsegmented count, complete component estimate, draft tail, automatic plan, changed result estimate (times in ns), full ordinary count, selected estimate and cache entries. Only the probe owns a second tokenizer for comparison. First reference initialization 40.855/71.719 ms including contention with actor startup. Five cold and 30 warm estimates per size, actor persists across sizes. All 105 full-count assertions passed.

| Turns | Cold estimate | Warm estimate | Materialize warm | Full wire recount | Draft tail warm | Plan warm | Change last output warm |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | .504/.604 | .357/.529 | .012/.036 | .083/.135 | .148/.213 | .414/2.900 | .339/.570 |
| 40 | 1.837/2.340 | .852/1.114 | .055/.099 | .365/.492 | .147/.463 | .864/1.035 | .831/1.087 |
| 200 | 7.693/8.818 | 2.884/3.846 | .233/.460 | 1.567/2.041 | .148/.216 | 16.622/18.442 | 2.901/3.555 |

Peak 970 cache entries. Warm 200-turn plan rose from 3.838 to 16.622 ms median with target search. Iteration zero: 393319 ordinary before, 174914 estimated after including margins (reviewed 58346). Separate HTTPS stress without draft: 968994 → 114644 manual preview bytes, 377439 → 29394 ordinary. Automatic request 439944 bytes. All 200 pairs retained. Automatic selection replaced 122 results instead of 197; manual still replaces 197. Identical retry body. Repetition-only input now saves zero bytes and writes no checkpoint. Synthetic usage tests arithmetic, not accuracy.

Five separate PTY launches per build, same 120×40 fixture, time to /login and first context indicator. Pass --baseline for M4. File cache not flushed. First launch outliers included. Peak RSS is maximum child process RSS in bytes, not total system memory.

| Terminal build | Render | First count indicator | Peak RSS | File bytes |
| --- | ---: | ---: | ---: | ---: |
| M4 6c8a681 rebuilt | 6.95/113.11 | n/a | 10354688 | 5972819 |
| Estimates ef28168 | 7.39/123.85 | 68.71/171.92 | 44302336 | 8351252 |
| Reviewed a5f726b | 7.21/8.19 | 42.51/46.43 | 44433408 | 9953324 |
| Revised c632342 | 7.15/107.87 | 41.18/148.42 | 44744704 | 10002876 |

Reviewed → revised desktop 10841764 → 10891268 bytes, integrity 7936246 → 7985846. The first revised launch accounts for both PTY maxima. Roughly 34 MB additional terminal RSS versus M4 already appeared with estimates alone. Vocabulary loads once, not per draft. Build comparisons do not attribute cost to individual symbols.

Dependency-only c5e8113: terminal 9969888, desktop 10858228, integrity 7952742 bytes; one cold launch 151.58/185.11 ms render/count, RSS 44269568. Against a5f726b, identical iteration-zero (ordinary, selected estimate) for 2/40/200 turns: (20089, 20489), (91719, 94551), (393319, 58346). The subsequent selection change comes from policy, not tokenizer IDs. [Upstream release checks](https://github.com/magimetal/magi-tokenizer/pull/33) cover generation and six encodings.
