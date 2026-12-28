# Context policy and release measurements

Experimental. See [controls and recovery](usage.md#inspect-and-reduce-context). No provider calibration or accuracy claim. No live provider traffic in these tests.

## What the estimate means

One Codex request projection feeds the existing serializer. The input includes current instructions and enabled skill metadata, one code_mode schema, user and assistant messages, raw provider items, calls and results, plus any proposed draft. A failed prompt-only turn is local history, not a new instruction. Thoughts, tool progress, outcomes, usage and checkpoints are not provider input. Account credentials and transport headers are outside the body.

Ordinary o200k_base tokens cover the entire uncompressed JSON body, not the provider's internal representation. The estimate adds 256 tokens plus 16 per item and 512 per raw item for uncertain framing. These are policy margins, not measured overhead or an upper bound. Opaque input is explicitly uncertain; keep it byte-for-byte. Component counts are independent diagnostics. Only accepted provider usage charges Meter; cached input is part of reported input, not a second charge or a discount against capacity.

### Evidence (policy revision 3)

Audit: 2026-12-28, ChatGPT subscription through Codex Responses only. The revision binds evidence to previews and apply decisions. No mapping or margin changed.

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

For `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra`, [the tokenizer findings](https://github.com/magimetal/magi-tokenizer/blob/2639b568feac4fc8a46ac62d315b0c5e5d5a79a9/docs/gpt-6-estimates.md) recommend ordinary `o200k_base` for local estimates. [magi_tokenizer blood-v0.2.1](https://github.com/magimetal/magi-tokenizer/releases/tag/blood-v0.2.1) closed [tokenizer #34](https://github.com/magimetal/magi-tokenizer/issues/34) with tests and guidance. The runtime did not change. This app stays on 0.2.0.

Upstream compared [eight synthetic inputs](https://github.com/magimetal/magi-tokenizer/blob/2639b568feac4fc8a46ac62d315b0c5e5d5a79a9/examples/blood/main_tests.blood) with [OpenAI's GPT-6.x tokenizer worker](https://developers.openai.com/api/docs/tokenizer) and Python tiktoken 0.14.0. The cases cover code, escaped JSON, whitespace including CRLF, CJK, Unicode composition, emoji and literal special-token spellings. We reran all eight with the pinned 0.2.0 using both `Tokenizer.new()` and explicit `.O200kBase`. Every ordinary ID, count and decoded byte matched.

The public selector groups models by family. Ordinary IDs cannot distinguish [base from Harmony](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken_ext/openai_public.py#L95-L141) because they share ranks and a split pattern. The vectors provide no independent subscription usage samples.

[LiteLLM](https://github.com/BerriAI/litellm/blob/4a4cab0f7208aea1fc55b2d0c9475962a42af02a/litellm/litellm_core_utils/token_counter.py#L1743-L1760) and [TiktokenSharp](https://github.com/aiqinxuancai/TiktokenSharp/blob/cae309ccee8905e36501f5178f92688dcf0d42f4/TiktokenSharp/Services/EncodingManager.cs#L57) use a fallback. The [31-text comparison](https://github.com/williamliu-ai/token-count-compare/blob/c66f57da4ba4f9980d3002a30a448fa6fac8e143/README.md) did not test 6.2 or 6.3. These checks cannot verify special tokens, service framing or a subscription mapping. [OpenCode](https://github.com/anomalyco/opencode/blob/a8fe768419b218adf18861efc1f11dd5c4de6dad/packages/core/src/session/compaction.ts#L1241-L1271) and [Pi](https://github.com/earendil-works/pi/blob/d5c6ac060b2949b62a0ff274da7e27fb10ed0cbb/packages/coding-agent/src/core/compaction/compaction.ts#L192-L265) estimate additions after measured usage. Here we can recount the actual next serialization, even when a view changes.

Verified only (default) needs both values for automatic reduction. Off still checks known comparable limits. With either value unknown, manual review works. Local explicitly uses the reference estimate against a user-specified input ceiling, not a provider denominator. The ceiling already represents usable input. Clamp it to verified usable input when both values are known. Never subtract reserves twice. Tokenizer failure blocks reduction and dispatch under an enforced limit. [Ranges, scope and reset](usage.md#change-context-settings).

## Ownership and invalidation

[magi_tokenizer 0.2.0](https://github.com/magimetal/magi-tokenizer/tree/bab9fafb1ffb8ec37def9616e9f391f4937727d3/blood) replaces the temporary 0.1.1 relocation. Apache-2.0; see upstream LICENSE and NOTICE. Blood 0.0.25 resolves blood-v0.2.0 without aliases, new grants, scripts or FFI.

One scoped actor owns borrowed vocabulary tables. One job and result slot, one engine producer. Count cache stores at most 2048 BLAKE3 hex keys and counts; clear on capacity. Reuse immutable byte counts only under the same tokenizer. Split long strings at scanner-piece boundaries around 8192 bytes; leave long pieces intact. Warm edits replace the final user text suffix and request trailer from a fixed word/punctuation boundary, not independent BPE sums. History is not scanned per frame. At or above trigger use the full planner again.

Stage rejects stale session or revision results. Edits replace a single pending preview. Commands invalidate the warm prefix. Identity includes workspace, settings, model, effort, controls revision, effective policy, instructions, skill metadata, history length and schema. The engine is the sole writer. It polls settings and rules every two seconds while watching a draft or panel. No periodic count for an idle empty editor. An in-progress count can delay engine commands, not keyboard input or drawing. Dispatch rebuilds the projection at each step with the turn's controls and instructions.

One preview can run and one can wait. The pending slot owns at most 1 MiB of draft text and has one queued notification. A new command invalidates the pending slot. If the notification crosses that command, it moves behind it. The engine checks generation after each paired count. It never abandons a reply. It checks workspace, settings, backend and instructions again before publishing an estimate. A full signal channel delays optional delivery until a monitor wake. No per-edit task or second production vocabulary. Stop and review decisions retain their direct paths.

Revoke and skill-directory save invalidate the displayed estimate at command submission. The next preview watches the unchanged draft even when the save conflicts. Unsolicited grant updates do not start a preview. A persistent workspace or settings failure produces one unavailable result per relevant change. The two-second checks continue. Failed delivery clears the suppression key for retry.

Stop cancels a mandatory plan at a count boundary. The worker finishes its current count and the engine receives that reply before it checks cancellation. A draft edit can supersede an optional preview, not a mandatory plan. Cancellation, obsolete work and tokenizer failure have different outcomes. The winner still requires a full count before use.

The digest cache holds at most 147,456 payload bytes (64-byte hex key plus eight-byte count per entry). This excludes allocator overhead, the vocabulary, owned history, working requests and editor. Automatic search counts the whole wire body and allowances for each candidate. Only the original and final choice need component diagnostics. Manual reduction still uses full counts. A single projection or tokenizer call cannot yield midway. These limits do not bound elapsed time. See [frontend measurements](frontend-measurements.md).

Executor guidance appears once after the working directory, before project rules and skills. Effective rules resolve Session → Workspace → Global → Default, individually. Direct reports host authority, shell approval and file restrictions. Eligible Isolated reports workspace scope, independent shell writes, limited reads, no fork, pipelines or network and discarded stderr. Full Access cannot relax OS limits. Denied shell → file-only advice. Unavailable Isolated → no host actions. Guidance is not enforcement or evidence of verification.

Backend eligibility participates in warm cache keys and compact tickets even without settings changes. A stale manual ticket cannot publish. Dispatch validates authority while retaining the turn instruction snapshot and byte-identical retries. Review text and navigation add no request bytes. Verified only remains the default. Run `INTEGRITY_FIXTURE=isolated dist/integrity guidance-probe` for full serialized body deltas (wire bytes, ordinary tokens with the probe encoding, not billing).

## Reduction and durability

Verified usable input = effective capacity minus reply and safety reserves. Defaults: 258400 − 16384 − 8192 = 233824, trigger 210441 (90% rounded down), target 175368 (75%). At trigger, try the full eligible cut, then up to eight search steps at completed turn boundaries to retain more history if target permits. Manual review tries the full eligible cut. Recount each candidate; require fewer bytes and over 32 tokens saved. Target is not guaranteed. If the request still exceeds the enforced limit, stop.

Keep the active chain and three newest closed turns by default. Require ordered call/result pairs. Keep IDs, user and assistant text (including all repetitions), opaque input, failed and uncertain work. References replace only older successful results above the byte threshold. They identify original event and byte count, not all dependencies. Preserve all bypasses reduction. No summary model, tool or extra provider request. A provider context refusal ends the turn. Only before accepted work can /restore retrieve that submitted prompt for editing. No automatic replay.

Read checkpoints newest first. Validate session, prefix length, model for reductions, complete-turn cut and BLAKE3 of typed JSON events with newlines. Ignore v1 summarize=true. Accept other v1 reductions only for the original retention defaults and recomputed eligible cut. A v1 zero cut restores across models. New v2 reductions bind the prefix digest to cut, protected turns and minimum bytes. Changing those settings excludes incompatible views, not the original events. Stale or unsupported points fall back to earlier valid history. Invalid committed JSON remains a journal error. The digest does not authenticate history.

Manual tickets bind history, disk settings, session context, control revision and instructions. Preview, apply and send compute the same revision from the cached and current shared settings. Changes to new-session defaults alone do not change it. Send checks authority separately. Revalidate before publication. One acknowledged checkpoint at most per step. Failed append follows pending repair; no model or tool work during repair. Older binaries cannot read the checkpoint event. Compaction never deletes original data.

### One-turn exception

Context changes, including Undo, reserve an idle worker before Stage enters the confirmation screen. If the worker is busy, the action does not queue and Esc closes the inspector without stopping other work. After admission, Stage keeps the panel open until the worker acknowledges the session and operation and the user closes the result with Esc. It discards early submits instead of replaying them. A skipped operation during a switch also receives an acknowledgement. A new session ignores old replies.

The worker pages through eligible returns using the projection's typed predicate. Only the selected event index and an input fingerprint live on the desk. The ticket also binds the reviewed ordinal, current selection and draft. Apply resolves the occurrence again and plans the actual draft. Manual reduction and full restore must fit too. At send the worker consumes the exception, checks the original prefix and pins the occurrence through search and every model step. A stale or unfit choice cannot silently drop the event. Automatic checkpoints record only the ordinary cut. Existing v1 and v2 records describe retention, not estimates, so compatible cuts survive evidence revisions. Forks strip checkpoints and start without a selection or sharing permission.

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
