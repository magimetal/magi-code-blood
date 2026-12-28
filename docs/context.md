# Context policy and release measurements

Experimental. See [controls and recovery](usage.md#inspect-and-reduce-context). No provider calibration or accuracy claim. No live provider traffic in these tests.

## What the estimate means

One Codex request projection feeds the existing serializer. The input includes current instructions and enabled skill metadata, one code_mode schema, user and assistant messages, raw provider items, calls and results, plus any proposed draft. A failed prompt-only turn is local history, not a new instruction. Thoughts, tool progress, outcomes, usage and checkpoints are not provider input. Account credentials and transport headers are outside the body.

Ordinary o200k_base tokens cover the entire uncompressed JSON body, not the provider's internal representation. The estimate adds 256 tokens plus 16 per item and 512 per raw item for uncertain framing. These are policy margins, not measured overhead or an upper bound. Opaque input is explicitly uncertain; keep it byte-for-byte. Component counts are independent diagnostics. Only accepted provider usage charges Meter; cached input is part of reported input, not a second charge or a discount against capacity.

### Evidence (policy revision 2)

The [Codex catalog](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/models-manager/models.json) gives nominal context_window. Codex [defaults to 95%](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/protocol/src/openai_models.rs#L410-L412) and [computes usable context](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/protocol/src/openai_models.rs#L621-L625) once. For gpt-6.2-sol use 500000, not max_context_window 872000 or the [public API](https://developers.openai.com/api/docs/models/gpt-6.2-sol) window 1050000. These are not interchangeable routes or an account-specific guarantee. Discovery reads slug, visibility and reasoning levels, not authoritative capacity or tokenizer metadata. It cannot expand this list.

| Exact IDs | Nominal → effective | Encoding |
| --- | ---: | --- |
| gpt-5.5, gpt-5.6-sol, gpt-5.6-luna, gpt-5.6-terra | 272000 → 258400 | o200k_base |
| gpt-6.2-sol, gpt-6.1-sol, gpt-6.1-terra | 500000 → 475000 | unknown |
| gpt-6.3-astra, gpt-6.2-astra, gpt-6-astra, gpt-6-sol, gpt-6-luna | 272000 → 258400 | unknown |
| gpt-4o, gpt-5 | unknown | o200k_base |
| all others | unknown | unknown |

[Official tiktoken mapping](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken/model.py#L6-L38) and [lookup](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken/model.py#L88-L106) resolve the four catalog GPT-5 IDs via its published gpt-5 rule, not individual literal entries. No runtime prefix matching here. No verified GPT-6 encoding. A vocabulary being available does not prove a model uses it.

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

Manual tickets bind history, disk settings, session context, control revision and instructions. Revalidate before publication. One acknowledged checkpoint at most per step. Failed append follows pending repair; no model or tool work during repair. Older binaries cannot read the checkpoint event. Compaction never deletes original data.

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
