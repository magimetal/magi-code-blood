# Context policy and release measurements

Experimental. See [controls and recovery](usage.md#inspect-and-reduce-context). No provider calibration or accuracy claim. No live provider traffic in these tests.

## What the estimate means

One Codex request projection feeds the existing serializer. The input includes current instructions and enabled skill metadata, one code_mode schema, user and assistant messages, raw provider items, calls and results, plus any proposed draft. A failed prompt-only turn is local history, not a new instruction. Thoughts, tool progress, outcomes, usage and checkpoints are not provider input. Account credentials and transport headers are outside the body.

Ordinary o200k_base tokens cover the entire uncompressed JSON body, not the provider's internal representation. The estimate adds 256 tokens plus 16 per item and 512 per raw item for uncertain framing. These are policy margins, not measured overhead or an upper bound. Opaque input is explicitly uncertain; keep it byte-for-byte. Component counts are independent diagnostics. Only accepted provider usage charges Meter; cached input is part of reported input, not a second charge or a discount against capacity.

Model evidence: [Codex model catalog](https://github.com/openai/codex/blob/f8cc658d4616a071489aa0d2d67a04b57cb20412/codex-rs/models-manager/models.json) and [tiktoken mappings](https://github.com/openai/tiktoken/blob/79dc2c0533685b893616c78160b5d9e40876e724/tiktoken/model.py). Exact allowlist; no wildcard at runtime.

| Model IDs | Capacity | Encoding |
| --- | ---: | --- |
| gpt-5.5, gpt-5.6-sol, gpt-5.6-luna, gpt-5.6-terra | 272000 | o200k_base (GPT-5 mapping) |
| gpt-6.2-sol, gpt-6.1-sol, gpt-6.1-terra | 500000 | unknown |
| gpt-6.3-astra, gpt-6.2-astra, gpt-6-astra, gpt-6-sol, gpt-6-luna | 272000 | unknown |
| gpt-4o, gpt-5 | unknown | o200k_base |
| all others | unknown | unknown |

Unknown encoding means reference wire count only. Unknown capacity means no percentage. Either disables automatic reduction, not manual review. Tokenizer failure disables reduction and blocks dispatch when the app should enforce a known window.

## Ownership and invalidation

[Tokenizer provenance](../vendor/tokenizer/README.md): Blood 0.0.22, magi-tokenizer blood-v0.1.1 at a833f25da8436ec0293268bd56c7686742742847. External tagged consumer built successfully. Namespace magi conflicts with magi.* in this workspace; no package aliases on this compiler. Local relocation, no additional grants, no lockfile change, no dependency on a compiler upgrade.

One scoped actor owns borrowed vocabulary tables. One job and result slot, one engine producer. Count cache stores at most 2048 BLAKE3 hex keys and counts; clear on capacity. Reuse immutable byte counts only under the same tokenizer. Split long strings at scanner-piece boundaries around 8192 bytes; leave long pieces intact. Warm edits replace the final user text suffix and request trailer from a fixed word/punctuation boundary, not independent BPE sums. History is not scanned per frame. At or above trigger use the full planner again.

Stage rejects stale session or revision results. Edits replace a single pending preview. Commands separate notification generations and invalidate the one warm prefix. The engine checks effective workspace, settings, model, effort, controls revision, instructions, skill metadata, history length and schema. Provider, tokenizer and policy are fixed for this process. The engine is the sole writer; history changes only during commands. It polls settings and rules every two seconds while watching a draft or panel, without counting an unchanged snapshot. No periodic count for an idle empty editor. One in-progress count can delay subsequent engine commands, not keyboard input or drawing. Dispatch reconstructs the projection at each step with the turn's settings and instructions.

## Reduction and durability

Usable input = capacity minus 16384 reply and 8192 safety, saturating at zero. For 272000 this gives 247424, trigger 222681 (90% rounded down), target 185568 (75%). The target is not a guarantee. Keep the active chain and three newest closed turns; require ordered call/result pairs. Never drop a call ID, user message or raw record. In older successful completed turns only, replace successful results over 2048 bytes with JSON references to original event and byte count. Failed or uncertain work stays intact. An optional extractive pass collapses consecutive identical lines in long assistant messages, marks the omission and retains unique lines. No summary model, tools, extra request, or recursive summarization. A reference cannot convey all dependencies in a result: inspect the original before relying on details.

Recount after each candidate. Require fewer bytes and more than 32 tokens saved. No useful reduction means unchanged view or a terminal refusal if even the smallest accepted candidate cannot fit. A recognized provider context-length error is terminal. No automatic replay of effects.

A version 1 Checkpoint records session ID, model, prefix length, BLAKE3 of the typed JSON events with newlines, exclusive cut and extraction flag. The version defines Codex projection and retention policy. A zero cut restores originals. Validate against the original prefix and recomputed eligible range, newest first. Ignore incompatible or stale typed checkpoints. Invalid committed JSON remains a journal error. The digest detects stale data; it does not authenticate history. Recheck manual preview ticket and active configuration before publication. One acknowledged checkpoint at most per step. Failed append follows normal pending repair; no model or tool work during repair. Older binaries cannot read the new event. Checkpoints are not deletion or private-data retention controls.

## Reproduce

Apple M5 Pro, arm64 macOS 27.0.1, Blood 0.0.22 (609f4152), release builds. Commands in [development](development.md#context-verification). Synthetic data only. Timings in milliseconds, median / maximum, not percentiles or service guarantees.

Run the integrity context-probe five times. Each process uses 2, 40 and 200 completed turns, each with one 4500-byte Unicode result and one decision. A 40000-byte draft gets a one-digit edit. Each iteration also replaces the last result's final digit. Rows on stderr: turns, iteration, tokenizer init, projection plus serialization, full unsegmented count, complete component estimate, draft tail, automatic plan, changed result estimate (durations in ns), full ordinary count, selected estimate and cache entries. The probe alone owns a second tokenizer for independent comparison. First reference initialization 43.925 / 46.647 ms including contention with actor startup. Five cold component estimates per size, 30 warm per size. Actor persists across sizes. No mismatches in 105 full-count assertions.

| Turns | Cold estimate | Warm estimate | Materialize warm | Full wire recount | Draft tail warm | Plan warm | Change last output warm |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | .499/.510 | .352/.367 | .011/.015 | .081/.091 | .145/.149 | .395/.431 | .331/.379 |
| 40 | 1.901/2.157 | .842/.912 | .053/.068 | .360/.384 | .146/.150 | .850/.862 | .818/.875 |
| 200 | 7.745/8.660 | 2.894/3.537 | .237/.447 | 1.560/1.972 | .146/.193 | 3.838/3.975 | 2.902/3.235 |

Cache peaked at 970 entries in the probe. Full estimates include separate item counts and are slower than a wire-only count. The tail path avoids this work below trigger. At stress size the planner includes reduction: 393320 ordinary before, 58347 estimated after including margins. The separate HTTPS test_context_auto (no draft) measured 968994 → 114644 preview bytes, 377439 → 29394 ordinary in one run. Temporary paths vary. All 200 pairs retained, 197 results replaced. Same body on retry. Synthetic usage is not paired model evidence. Five test_context_manual runs, eight turns: replan plus append and acknowledgement 1.18/1.23 ms; ten new processes through reopen 6.74/7.92 ms (validation on next projection, not included).

Five separate PTY launches per build, same 120×40 fixture, time to /login and first context indicator. Pass --baseline for M4. File cache not flushed. First launch outliers included. Peak RSS is maximum child process RSS in bytes, not total system memory.

| Terminal build | Render | First count indicator | Peak RSS | File bytes |
| --- | ---: | ---: | ---: | ---: |
| M4 6c8a681 rebuilt | 6.95/113.11 | n/a | 10354688 | 5972819 |
| Estimates ef28168 | 7.39/123.85 | 68.71/171.92 | 44302336 | 8351252 |
| M5 | 7.21/8.19 | 42.51/46.43 | 44433408 | 9953324 |

Original baseline artifacts: terminal 5956268, desktop 6861332, fixture 5458502 bytes. M5 desktop 10841764, fixture 7936246. Material cost: about 34 MB additional terminal RSS already present with estimates alone. Vocabulary is loaded once, not per draft. Mach-O __TEXT grew from 5849088 to 8208384 to 9797632 bytes. The embedded tokenizer accounts for much of the increase, but not all; these are build comparisons, not per-symbol attribution. No budget or production performance claim.
