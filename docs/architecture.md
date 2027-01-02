# Architecture

magi-code: Blood Edition is a ground-up remake of [magi-code](https://magi-code.app) in Blood. One core drives two front ends: a terminal app and a desktop app.

## Rules

1. **One core, two skins.** Front ends draw the shared `Stage` and pass keys to it. They hold no agent logic. A feature is done when both front ends have it.
2. **One model-facing tool.** The model sees `code_mode`. Scripts call `read`, `edit`, `write` and `bash`.
3. **Native Blood first.** Use `std` and first-party packages before writing code. Add C only when no Blood route exists.
4. **Effects at the edges.** The agent loop needs services for the model, tools, clock and storage. Tests replace them and run offline.
5. **Libraries stand alone.** A reusable package never depends on the app.

## Packages

| Package | Job | Reusable |
| --- | --- | --- |
| `packages/core` | Events, state, agent loop, sessions | No |
| [`codex`](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md) | ChatGPT subscription login, token refresh, Responses streaming | Yes |
| [`codemode`](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/packages/codemode/README.md) | Runs JavaScript in a child process with host functions | Yes |
| [`anthropic_messages`](../packages/anthropic_messages/README.md) | Messages request blocks and complete SSE event decoding, with caller-owned transport | Yes |
| [`openai_compat`](../packages/openai_compat/README.md) | Streaming Chat Completions request and reply types, with caller-owned transport | Yes |
| `packages/tools` | `read`, `edit`, `write`, `bash` for scripts | No |
| [`gore`](https://github.com/magimetal/blood-gore/blob/0d6a828592dc9c4926f18b42be5609fa3053926f/README.md) | Blood simulation, and a painter that turns it into pixels | Yes |
| [`proctail`](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/README.md) | Owns a command process group and captures a bounded byte tail | Yes |
| [`skillmd`](https://github.com/magimetal/blood-skillmd/blob/908c0954006c0dff2201672ac4aaf63903c7857f/README.md) | Parses `SKILL.md` headers and discovers metadata across ordered roots | Yes |
| `packages/app` | Everything that both front ends share | No |
| `packages/tui_main` and `packages/desktop_main` | Grant `std.sys.Host` and dispatch workers before opening either UI | No |
| `packages/tui` | Terminal adapter on `tui`, shared with `tests/interactive` | No |
| `packages/desktop` | Window adapter on `ui` and `ui.app`, shared with `tests/interactive` | No |
| [`ps`](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/VENDOR.md) | Vendored PsychoScript JavaScript engine | Upstream |

The [standalone libraries](../README.md#reusable-blood-packages) expose no `magi.*` types. Codex owns transport and the login protocol. Magi owns the account UI, route selection, session state and billing policy. The script runner owns the child protocol, not host permissions or output shortening. The painters own the pixel buffers, not a display or timer. Keep those boundaries in [independent consumer checks](development.md#check-packages-before-sharing).

## Flow

1. A front end gives each key to `Stage.press`. `Stage` holds the prompt, the transcript layout and the lists of sessions and models.
2. `Stage` sends a `Command` to `Engine`. `Engine` runs commands in order in its own task. `Stop` does not wait in that queue.
3. `Engine` answers with `Signal` values. The pump joins them into beats and drives the animation.
4. The front end gives each beat to `Scene.hear` and draws again. With no work and no animation, nothing is drawn.

## Login and session ownership

The worker maps an opaque Codex login to a process-local generation. Scene echoes the generation it has actually received when submitting text or confirming history. This counter is independent of catalog revisions. Neither commands nor signals need an account ID. The worker compares the generation and confirms the store before accepting the prompt. Only the worker waits for credential writers.

A fresh desk binds on first use. Loading a transcript restores no sharing permission. A continuation names one desk and one generation. Logout cancels active work and retires queued authority at the gate, then the worker attempts removal. A change drops grants, offers, tier reports and preview validity, not preferences or project history. The turn watcher and host approval checks use the same expectation as discovery, planning and Responses. Core records known outcomes before resolving interruption status.

## Decisions

### Code mode runs in a child process

PsychoScript enforces time and heap limits, but `const o = { get a() { return this.a } }; o.a` overflows the native stack and ends the process with SIGSEGV (seen on Blood 0.0.22). Blood cannot catch that. Each script therefore gets its own child process. The child has no file, network or process access. It asks the parent to run each tool call. The parent must pass an explicit environment, because a child inherits the full environment by default.

Code Mode itself is not a sandbox. The application supplies an empty script environment. Per host request, magi.tools selects one Executor from the turn snapshot: Direct uses host privileges, Seatbelt uses fresh sandboxed workers. Only the parent can approve, persist intent, charge the turn and accept results. The isolated worker offers metadata, then waits for explicit read-only inspection or dispatch. After inspection it accepts only a separate reviewed commit. See [decision and limits](isolation.md).

The executor owns the exact original and immutable operation. The engine serializes host actions within a call, so an expiring decision ID refers to just one suspended request. It never persists this binding. Transient review signals carry bounded comparisons to Stage. Scene correlates them with durable steps and outcomes in turn order by call and ordinal. A missing outcome stays unknown. Review state has no provider or journal codec. Each launcher bounds both signal and display queues at 16 messages and closes its inbox before joining workers.

The time limit counts only the time that a script computes. Time in a tool call does not count, because `bash` has its own limit.

Standalone programs dispatch `codemode.CHILD_ARG` to `codemode.child_main()`. Magi uses `magi.app.worker()` first. On Darwin it replaces the trusted bootstrap with the same executable, keeping only standard I/O and no inherited environment. The interpreter starts in / for Isolated jobs. This removes inherited handles, not host system call authority. Neither app needs a privileged service.

### PsychoScript ships with Code Mode

The app pins `codemode` and resolves its PsychoScript sibling (`ps`) from the same blood-codemode Git commit. The workspace grants only `.Clock` to `ps` through `codemode`. The engine takes `regex` from the Blood release. See [the vendor notes](https://github.com/magimetal/blood-codemode/blob/9f38ffceb8a797effa4b86b6707c29f8beefd2b7/vendor/psychoscript/VENDOR.md) for the upstream revision, patches and update instructions.

### Verified Codex transport

The in-tree `openai_compat` package encodes and decodes the streaming Chat Completions subset. It has no transport, credential, UI or Magi dependency. `magi.app` projects session events, validates calls and owns the separate route and its settings.

Both executable roots provide codex.Secure and magi.app.Browser. Engine.serve_live resets endpoint options and installs codex.Verified(codex.SYSTEM_CA) over Blood HTTP. Only the trusted parent handles credentials. Launch Services opens the authorization page. TLS stays inside the process, with no experimental fallback. See [decision and route table](secure-transport.md).

### Command output

Blood's `std.sys.run_bytes` stops the producer on overflow. A build must be able to finish even when only its last diagnostics fit. [proctail](https://github.com/magimetal/blood-proctail/blob/3e60df876a3b0e0bfe88d09053c4fdf6310ae1dc/README.md) uses `spawn_io` to keep reading, count discarded bytes and stop the owned group on return. Code Mode and file workers still use their own bidirectional protocols.

Magi's tools own shell policy, permissions and result presentation. They choose the command, environment, working directory and earlier shell or turn deadline. Direct merges stderr with stdout. Isolated discards launcher stderr and requires a leading `!` on stdout. Tools checks that first byte before capture, so it never counts toward the 1 MiB tail or dropped bytes. Without it, even exit 125 cannot prove the command ran. Tools maps spawn phases, decodes the tail with lossy UTF-8 and reports the existing `Ran` result. See [stopping a command](execution-controls.md#stopping-a-command).

### Skill discovery

The worker in `magi.app` resolves the project root and checks the repository skill directory before adding it. The home directory comes next, then configured paths in order, with `~/` expanded by the app. Both the picker and the prompt use this same root selection.

`skillmd` reads a bounded prefix through `std.sys.Fs` and returns the first 256 unique names with descriptions and paths. The app applies preferences afterwards. A disabled skill stays in the picker and still shadows later definitions. Only the app serializes enabled metadata into the prompt, with a 32 KiB budget for JSON lines. Discovery never activates skills or loads supporting files.

### Next request and retained history

`magi.app` uses the same event selection and Codex request serializer for preview, planning and dispatch. Only the app imports the [pinned tokenizer](context.md#ownership-and-invalidation). The engine owns an independent scoped counting task, never a vocabulary per edit. Both adapters invalidate through Stage. Rendering does not scan history. See [policy, identity and measurements](context.md).

Before a provider call, the model layer can return `Prepare`. Core records the checkpoint through the existing journal and invokes preparation once more on acknowledged events, without charging a model step. The manual path uses the same publication function. Original events still drive the transcript, tool recovery and metering. A checkpoint is neither a user instruction nor proof that an effect occurred.

Core resolves each context override separately. App combines effective controls with pinned model evidence. Disk settings and session overrides participate in preview identity, not permission epochs. A typed provider context refusal ends the turn. Only first-step refusal offers editable recovery. Stage keeps refused prompts by session in submission order and ignores duplicate recovery signals.

### Sessions are append-only JSON Lines

One event per line. State is rebuilt by replaying events through the same reducer that the live app uses, so a resumed session and a live one cannot differ in logic.

- The shared scene accepts a prompt into the worker queue only after all destination changes have replies. A failed switch requires explicit confirmation. Each queued prompt either starts with a saved `TurnStarted` or returns as a rejection. A fresh desk shows its intended directory before the first write.
- The worker saves the opening record and user text before contacting the provider. Only `response.completed` accepts a stream. Retry discards speculative items and resets live text and thoughts, not prior usage. All reply records precede tool dispatch.
- The synchronous step callback must allow a host action before it starts. A failed write refuses that action and all later actions in the script. A known script result stays pending until saved. A result must be committed before another provider request.
- The journal opens for append, writes the JSON line including its newline, then closes. Only success publishes a fact. A reported failure can still leave a complete line. Recovery compares decoded events by position, repairs a torn tail by atomic replacement and retries only the missing suffix. Invalid committed lines stop recovery. Neither append nor atomic repair promises power-loss durability (no fsync). This protocol assumes a single writer.
- Engine enforces that assumption with a retained sidecar descriptor before creation, tail repair or reconciliation. It never waits on a busy candidate. See [execution controls](execution-controls.md) for the design and file guarantees.
- Scoped settings resolve independently by field. The gate matches decisions outside the serial queue. After each decision, check settings, cancellation, time and target again. A failed intent vetoes the operation. A failed outcome preserves the result for storage-only recovery.
- Activity events never become provider items. Requested rows become unknown when the parent closes without a confirmed completion. Approval payloads live only in the UI and pending host request.

Opening a session validates the first record, identifier and absolute directory. Missing call results get an unsuccessful interruption record with unknown completion before any further requests. Recovery never replays side effects. Exactly-once dispatch applies only to accepted calls within a provider retry, not across crashes or independent requests.

The desk takes its starting model and effort from settings once. Its first write includes a local `Selected` event. A verified Open adds one to a legacy journal after recovery. Forks take the last pair in the selected prefix, or the current default if that prefix has none. They write one initial choice. These records never become provider items and don't count as history for consent. The worker resolves speed and sign-in separately for each turn.

A normal first turn appends its opening one event at a time. A desk that has not saved its opening keeps all opening events pending until publication succeeds. On `/save`, it stages the full JSONL opening if the path is absent or a regular file contains an exact byte prefix of that opening. The prefix can be empty, torn, or complete. A link, different bytes, or a check or read error leaves the journal and pending events untouched. The next retry checks again. Unlike appending to an existing journal, staging needs write access to the sessions folder. If only the journal is writable, `/save` refuses and keeps the events pending until folder access returns. A saved desk still uses journal reconciliation.

The worker rechecks the path and any prefix before renaming the staged journal under the lease. A matching prefix is a content check, not proof of who created the file. A program that ignores the lease can still change the path between the final check and rename.

A deliberate choice takes the settings lock, checks the previous settings and extensions, then commits the session choice under the journal lease before publishing the new default. These files aren't one atomic transaction. A failed journal write leaves the default alone. If settings publication fails after the journal commits, the worker reports the saved session choice and warns about the default.

### Local inspection and independent forks

The worker samples one page of journal heads. Stage keeps that page stable while the active desk continues to receive signals. Inspection takes a short nonblocking lease (or uses the desk's own), validates the opening and parses only newline-committed events. It never invokes recovery. Core checks call groups, step ordinals and turn boundaries for inspection, Open and request planning. A contradictory turn stops new cuts, but doesn't invalidate earlier completed turns. Only an explicit, verified Open can repair an interrupted prefix.

The picker ignores old reply serials. The worker consumes a single inspection receipt and compares file identity, metadata and a digest of all bytes, including any torn suffix, under the lease before deletion or branching. Stage separately protects its in-memory restoration queue. A fork copies canonical events through the selected event count under a new opening. It drops checkpoints because the session, prefix and policy are inputs to their validity. The child follows the ordinary destination and login admission paths.

Publication assumes a trusted sessions directory and cooperating writers. The fresh lease covers exclusive private staging, a final no-follow absence check and rename. Rename itself can replace a file. This is not protection from a hostile process that ignores the lease. Failure before publication cleans up owned staging on normal error exits. Forced termination can leave an unlisted temporary file. A directory sync error after rename reports a visible child, not a failed creation to retry.

### The desktop window is woken from another thread

`Runner.next` waits for window events. The pump runs in another task, so it posts an empty event through `WakeSys`. The app declares one other native function, `magi_open_authorization`, which opens the sign-in page.

### The front ends draw different blood

The desktop app draws `gore.Wall` behind the text, over the whole window. `Wall` moves heads of blood down tracks and stores the result as a height map. `Wall.paint` lights the height map and repaints only the tiles that changed. It paints the area behind the text darker.

The terminal app draws `gore.Pool` with `gore.Canvas` in the top rows. Each cell shows two pixels with a half block.

The [shared pump](../packages/app/pump.blood) schedules animation ticks. The scene and adapters control branding, layout and quiet behavior. The desktop adapter uses `Pool.pace` to set the speed of `Wall`. The speed changes gradually when work starts or stops. At rest, neither app repaints the blood.
