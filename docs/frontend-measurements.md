# Frontend measurements and limits

## Frontend reset: 745ff7b against c1be328

G3: terminal PTY and headless desktop passed Direct review. Refresh and discovery → 2 HTTP requests. Inspect and deny → 4, unchanged bytes. Fresh Inspect and Allow once → 6, one edit. Completed navigation and healthy follow-up → 7. Each run had one separate guard connection. Journal checks matched outcomes to turns, calls and operation ordinals. No saved grant or private comparison sentinel in requests. A separate run without permission overrides took six requests per adapter: ordinary read, then one mutation approval.

The nested Seatbelt probe returned exit 71 and sandbox_apply: Operation not permitted on this host. Both adapters passed refusal and recovery (five requests plus guard, StartupFailed, no mutation or Direct fallback). Positive Isolated UI editing remains unverified here. Native worker and launcher checks passed independently. This satisfies refusal coverage, not positive editing. Physical interaction and public sign-in are separate work.

Apple M5 Pro, macOS 27.0.1 arm64, Blood 0.0.22. Build integrity and terminal in dist in both checkouts using the same frozen release commands. Run `python3 -B scripts/probe-frontend.py --processes 10 "$parent" .`. Ten alternating pairs, seven iterations per size, 42 series each. Local UI checks overlapped. Timings in milliseconds except RSS. Compare medians and maxima, not individual requests.

| Metric | n per side | c1be328 median / max | 745ff7b median / max |
|---|---:|---:|---:|
| Warm planning, 2 turns | 60 | 0.4093 / 0.4647 | 0.4052 / 0.6729 |
| Warm planning, 40 turns | 60 | 0.8706 / 1.0140 | 0.8550 / 1.0463 |
| Warm planning, 200 turns | 60 | 11.8699 / 12.4652 | 11.6527 / 12.5638 |
| First planning, 200 turns | 10 | 20.8076 / 21.6431 | 20.5678 / 21.1484 |
| PTY render | 10 | 6.955 / 153.17 | 7.270 / 8.31 |
| PTY count | 10 | 41.035 / 188.70 | 42.375 / 49.69 |
| Peak PTY child RSS, bytes | 10 | 44515328 / 44613632 | 44498944 / 44744704 |

Small differences in planning and PTY medians point in opposite directions. No typing or network speedup claim. Hosted CI checks completeness, not timing thresholds. Results below are historical. Earlier production gates and sandbox experiments no longer define M7.

## Sandbox review: dc74ca9 against c1be328

Apple M5 Pro, macOS 27.0.1 (26A434), SDK 27.0, Blood 0.0.22. Frozen release binaries from detached checkouts. Ten alternating pairs using the same probe sample and aggregation functions with external terminal paths, seven iterations per size, 42 series per side. Other native checks overlapped measurement. No speedup claim.

| Metric | n per side | Reviewed median / max | Updated median / max |
|---|---:|---:|---:|
| Warm plan, 2 turns (ms) | 60 | 0.4652 / 0.7589 | 0.4579 / 0.7436 |
| Warm plan, 40 turns (ms) | 60 | 1.0152 / 1.5021 | 1.0000 / 1.4271 |
| Warm plan, 200 turns (ms) | 60 | 14.2734 / 15.0831 | 14.0464 / 14.8362 |
| First PTY count (ms) | 10 | 68.800 / 90.28 | 67.705 / 76.72 |
| Peak PTY child RSS (bytes) | 10 | 44556288 / 44728320 | 44630016 / 44711936 |

The old outer policy allowed both 127.0.0.1 and ::1 on the fixture port. A local two-listener probe returned success on both. The new tcp4 rule returned success and EPERM respectively. Baseline stopped before interactive setup and resumed with the hardened driver. Do not infer historical IPv4-only enforcement from earlier successes. The application route remains numeric IPv4. See [verification](development.md#sandbox-checks).

### Local decision and verification map

Historical decision: hold for review. Base 1fb9d0c, reviewed c1be328, measured dc74ca9. No new synthetic merge or hosted run at that point. Later packaging experiments did not verify an installed worker and were removed from this milestone.

| Ticket | Local evidence | Missing |
|---|---|---|
| #5, #21 | Separate file launch policy, interpreter descriptor check, native file review. Package checks for XPC probe outside checkout. Virtualization host probe rejected invalid media (10005). | No distribution identity, disposable account launch, OS directory grant, script sandbox, guest, copy, import or default change. No production isolation. |
| #49, #16 | Both adapters: seven Direct captures, correlated denial then approval, no sentinel in journal or requests, healthy turn. Five refusal captures each, unchanged file and recovery. Settled 60-second and normal suites passed. | Positive-only gate returned 1 before authentication. Worker profile refused with exit 71. Neither positive UI proof nor hosted CI. No physical or live-account checks (#52, #32). |
| #51 | Empty Complete creation for nonempty content reproduced a real erroneous dispatch in the fault actor. Now refused. Valid creation followed by missing, restored-success or duplicate reply left exactly the expected bytes and Unknown. Exact 32-byte fragmented phase accepted, 33-byte and coalesced phases refused. | Consistency checks cannot authenticate undisclosed bytes or prove arbitrary fragmentation schedules. |
| #34, #36, #41 | Existing stale target, same-inode, budget, Stop and recovery tests retained. Parent waits for EOF and clean exit after a terminal answer. | No atomic publication, power-loss guarantee, supervised guest termination, full saturation or revocation-latency series. |
| #25, #46 | Existing denied-shell guidance, wire, Stop and planning tests. Matched measurements above. | No VM guidance or new build capability. Count remains indivisible. |

Baseline: 158 package tests. Updated: 160. Guarded release repeated those counts without refusals. Both: two interactive package tests, check, three lints, four frozen release builds, 75 HTTPS, three Seatbelt runs, 107 integrity, context UI, frontend probe, Markdown, distribution, lock and diff checks. The added native phase test brought the repeated integrity run to 108. These results do not include an Isolated UI success. The new named positive job must fail if setup is unavailable.

Corrections during verification: the first fault assertion assumed a stored ToolStep ordinal. It now derives the ordinal. The first package-only XPC experiment released an inactive connection and terminated with signal 5. The corrected seal check does not create a connection. A substitution test initially checked the wrong bundle. It now builds and verifies a second valid signed helper before substitution. A temporary formatting error in the architecture document was corrected. Earlier launcher edits and reversions and the possible production traffic described below remain historical incidents. Clean Git status cannot establish absence of earlier edits or external effects.

## Review rerun: 96f8970 against 1fb9d0c

At this revision the previous G3 criterion required successful nested editing. The host refused installation under the test restriction. Direct success and independent native Isolated success did not prove nested editing. Neither policy was relaxed.

### Final paired series

Warm 200-turn planning fell **28.3%**. First terminal count rose **0.34 ms**. Short warm plans rose by less than 0.02 ms, below the 0.1 ms investigation threshold. No typing or network speedup follows from these numbers.

Clean frozen release binaries at 96f8970b7aee94780a3e85de8bcb38c5a4a64c13 and 1fb9d0c69e662caa0d7ba64501e20344a2f907fa. Apple M5 Pro, macOS 27.0.1 arm64 (26A434), Blood 0.0.22 revision 609f4152. [Reproduction](development.md#interactive-frontend-verification): run scripts/probe-frontend.py with --processes 10, current directory and absolute built parent path. Order alternates each process pair. Both JSON records passed all workloads; 42 aggregates per side. Each process runs seven iterations per history size. First means iteration zero, not necessarily a cold filesystem. Median / maximum, ms except bytes.

| Measure | n per side | Parent | Candidate |
|---|---:|---:|---:|
| 200 warm plan | 60 | 16.4535 / 16.9138 | 11.8021 / 12.0729 |
| 200 first plan | 10 | 25.3293 / 25.4098 | 20.7208 / 20.8685 |
| 40 warm plan | 60 | 0.8490 / 0.8842 | 0.8662 / 0.8970 |
| 40 first plan | 10 | 1.7739 / 1.8039 | 1.7905 / 1.8137 |
| 2 warm plan | 60 | 0.4042 / 0.4394 | 0.4096 / 0.4379 |
| 2 first plan | 10 | 0.5496 / 0.5653 | 0.5488 / 0.5598 |
| 200 warm tail | 60 | 0.1461 / 0.1568 | 0.1493 / 0.1554 |
| PTY first render | 10 | 6.570 / 6.980 | 6.405 / 6.720 |
| PTY first count | 10 | 36.750 / 39.580 | 37.090 / 37.540 |
| PTY peak child RSS (bytes) | 10 | 44,417,024 / 44,613,632 | 44,490,752 / 44,728,320 |

### Private process observations

One guarded journey per mode and scenario on the measured revision. No discarded warm-up for switches or active samples. The first switch back includes a deliberate hold. The 13-byte edit follows one completed turn. These observations are not thresholds.

| Measure (ms) | n per mode | PTY | Headless desktop |
|---|---:|---:|---:|
| Preview enqueue to start, edit | 1 | 0.03542 | 0.05650 |
| Worker service, repair, median / max | 2 | 0.01729 / 0.02192 | 0.01277 / 0.02092 |
| Context delivery to draw end, repair | 1 | 0.05829 | 0.05567 |
| Active draw, median / max | 29 | 0.02054 / 0.07383 | 0.00771 / 0.01487 |
| Edit to current estimate | 1 | 1.08 | 65.15 |
| Stop to disconnect / journal end | 1 | 25.84 / 26.01 | 9.16 / 9.43 |
| New / return with draft, medians | 5 each | 0.88 / 1.35 | 67.37 / 32.44 |
| Post-repair submit to capture | 1 | 2.20 | 2.49 |

During one second of streaming both adapters had 29 ticks, wakes and draws, zero jobs and zero wrap delta. Each emitted 3,277 observer bytes. Remaining output: 4,689 PTY bytes and zero desktop bytes. Quiet idle (2.2 s), paused review (0.5 s), watched draft (60 s after nine seconds settling) and prolonged fault (4.4 s after first error) had zero ticks, wakes, draws, jobs, comparisons or repeated deliveries. Review checked authority 12 times per adapter. Watched idle recorded 30 authority and 30 preview checks, 1,650 observer bytes, no other output and 0.01 CPU s each. Start and end RSS stayed at 45,792 KiB PTY and 72,192 KiB desktop. Fault checks continued twice; repair delivered once. Negative control detected one redundant terminal draw and two desktop draws. Before suppression the terminal fault test failed with two deliveries and two draws despite no other output.

### Native paste and Stop limits

Offline paste-probe warms one vocabulary and discards one of six passes. Five samples per step, ASCII repeated words, median ms. Each pass starts with an empty Stage. Full time includes projection, channel transfer and one indivisible count through reply. It is not measured Stop latency. Largest full time in retained samples: 6.941 ms. Other inputs and histories can cost more.

| Input bytes | Queued draft bytes | Write | Preview admission | Full time |
|---:|---:|---:|---:|---:|
| 1,048,575 | 1,048,575 | 0.14933 | 0.03042 | 6.76750 |
| 1,048,576 | 1,048,576 | 0.05779 | 0.03108 | 6.79517 |
| 1,048,577 | 0 | 0.05563 | 0.01925 | Not sampled |

Above limit the queued preview carries metadata only. The editor, one active preview, temporary text clone, serialized requests and worker buffers are separate from queued bytes. RSS is process memory, not a measurement of temporary allocations. Mandatory submission still plans the full input.

### What the checks cover

| Gate | Current evidence | Remaining limit |
|---|---|---|
| G0 | Same pinned toolchain, parent and workload. Clean detached builds, lock check, release guard and native suites. | macOS arm64 only. |
| G1 | Private Local factory rejects default client, missing route, wrong port and browser before starting engine. Test Net counts actual connections; only configured numeric origin allowed. No browser calls. Wrong CA: zero HTTP. Redirect: two HTTP, no follow. | Socket counts exclude guard connection. Shipping roots still install LiveSession and system roots. |
| G2 | Both adapters: refresh and discovery, logout and relaunch, rejected draft and /restore, second synthetic refresh before restored submit; queue, retry, Stop, settings save and conflict. Five switches back with draft. First return holds real destination acknowledgement until draft appears. | No real account, sign-in or public traffic test. Stale serial permutations in destination tests. |
| G3 | Direct: seven HTTP captures per adapter. Separate Inspect and mutation IDs, pending navigation, Denied then Completed, one edit, completed navigation, no grant, healthy next turn. Isolated: exit 71 preflight, StartupFailed journal, unchanged bytes, five captures including recovery. | Conditional positive case requires worker offer, live file-worker child at each decision and matching journal. Not run here. A startup status alone does not identify its cause. |
| G4 | Same-width restart tests compare both viewport edges and content, including desktop heading heights. Removed anchors clamp; zero follows bottom. Stable prefix reuse and reflow tested separately. | No 200-turn pixel recording. |
| G5 | Quiet, watched, review, persistent failure, repair and input after rest. Real draw negative control. Both adapters revoke via keyboard and pointer; pointer starts with remembered read. Conflict preserves second writer, draft and cursor. Changed effort changes estimate; restoring settings restores previous count. | PTY and headless only; physical devices, system IME and scale changes remain separate. |
| G6 | One pending draft and one notification. Held mandatory original, middle and winner counts, manual compact and shutdown. Live channel stays open through completion. Next plan receives distinct reply. Held obsolete preview and 400 navigation keys without admission covered separately. | Controlled worker replies exercise planner, not instrumented cancellation inside tokenizer. |
| G7 | Exact wire parity, checked limits, full verification of selected cut, journal and recovery tests, byte-identical retry. | No provider parity claim beyond local fixtures. |
| G8 | Matched process series and separate private observations below. No hardware latency threshold in CI. | No compositor, allocation trace, physical typing or network speed claim. |

### How to read the observations

Private observer records numeric markers on existing work. No snapshot timer or wake. Quiet intervals reject draws, pump wakes, ticks, comparisons, preview starts, deliveries and token jobs, including identical frames. Authority checks continue. Output from the observer is not screen output. Wrap delta counts blocks processed between first and last draw, including unresolved blocks. Direct comparison marker follows unified diff construction, not navigation. Child process comparisons are not observed. The headless feeder polls every 50 ms for shutdown; it does not post idle UI events.

The command driver measures monotonic input write to matching state marker (after PTY draw or desktop turn), not physical display. Private timings cover admission just before slot lock to engine preview start, count receive to computed result, pump context signal to next draw end, and draw callback body. They include instrumentation and scheduling overhead. A phase can start or end mid-pair. Only complete pairs contribute to latency. Neither presentation nor tokenization is preempted.

### Historical series

Reviewed f027e43: warm 200-turn median 16.4537 → 11.5121 ms (60 per side); first PTY count 36.645 → 36.995 ms (10 per side). Hosted job 160609239029 tested merge 3ca6546: 154 package, 75 HTTPS, 107 integrity passed. Both Isolated UI positives blocked. Earlier series and limits follow; these are not current-head results.

Warm planning for 200 turns fell 27% in this workload. This measures local planning, not network latency or typing speed. Interactive Isolated approval remains blocked. Do not remove outbound restrictions to get a passing result.

## Historical method and results

[Reproduction](development.md#interactive-frontend-verification). Apple M5 Pro, macOS 27.0.1 arm64 (26A434), Blood 0.0.22 (609f4152), magi_tokenizer 0.2.0 (bab9fafb1ffb8ec37def9616e9f391f4937727d3). Release, frozen, no live account. No controlled background load. Headless window, no physical screen scale. PTY xterm-256color 120×40. Fixed synthetic inputs, disposable paths. Probe prints JSON per checkout; interactive runs emit JSON measurements and scenario counts. No p95 from short series.

Parent 1fb9d0c69e662caa0d7ba64501e20344a2f907fa vs 627578a381cad9c75599cf6ceb1ae81449240630 (last production change). Three processes per revision, alternating order. Seven samples per size and process; first separate from six warm. Direct ordinary reference loads a second vocabulary in the probe only. RSS below comes from separate signed-out PTYs. Numbers are median / maximum; times in ms. No missing rows, failures or timeouts in this series.

| Measure | n per side | Parent | Candidate |
|---|---:|---:|---:|
| 200 turns, warm plan | 18 | 16.458 / 16.928 | 12.025 / 12.201 |
| 200 turns, first plan | 3 | 25.187 / 25.347 | 20.749 / 21.060 |
| 40 turns, warm plan | 18 | 0.855 / 0.887 | 0.868 / 0.885 |
| 2 turns, warm plan | 18 | 0.413 / 0.438 | 0.409 / 0.446 |
| 2 turns, first plan | 3 | 0.544 / 0.549 | 0.550 / 0.604 |
| 200 turns, warm tail | 18 | 0.146 / 0.157 | 0.150 / 0.163 |
| PTY first render | 3 | 6.56 / 6.57 | 6.71 / 117.75 |
| PTY first count | 3 | 37.95 / 38.63 | 37.35 / 149.49 |
| PTY peak child RSS, bytes | 3 | 44,630,016 / 44,630,016 | 44,531,712 / 44,793,856 |

Untreated warm plan median / max: 16.448 / 16.583 ms. Target set before tuning: improve median at least 10%; investigate short-session regressions over 0.1 ms. Earlier matched warm 200-turn medians: 16.416 → 11.775 ms. PTY outliers start before first render: earlier candidate 125.56 / 157.12 ms for render / count, fresh untreated launch 122.16 / 153.84 ms. Count minus render stayed near 32 ms. No startup improvement claim. CI gates sample completeness and behavior, not timings.

## Historical interactive observations

Clean 77add6e82a8fd85883f74a71a472a2710e5acfa0, one journey per mode. Monotonic input write to a matching semantic marker after terminal draw or desktop turn. Includes observer formatting and I/O, event batching and up to 20 ms polling for process/server conditions. Not pixel presentation. The 17 actions differ; their distribution is not a repeated keystroke benchmark. Stop measures server-side stream close and observation of second TurnEnded, not internal cancellation time.

| Observation, ms | n per adapter | PTY | Desktop headless |
|---|---:|---:|---:|
| Shared actions, median / max | 17 | 0.57 / 25.56 | 2.60 / 31.47 |
| Save skill paths to acknowledgement | 1 | 1.00 | 34.89 |
| New session to counted, median / max | 5 | 0.67 / 0.76 | 67.60 / 70.03 |
| Return with draft to counted history, median / max | 5 | 0.92 / 1.08 | 32.52 / 32.59 |
| Stop to close / journal | 1 | 52.16 / 52.32 | 51.70 / 51.94 |

At 627578a, after a saved turn, 13-byte draft and nine seconds to settle, both processes emitted zero bytes for 60 seconds. PTY CPU 0.01 s, RSS 45,680 KiB at both ends; headless CPU 0.00 s, RSS 72,208 KiB at both ends. Edit to estimate 0.69 / 34.14 ms, Enter to capture after settings invalidation and repair 2.38 / 26.97 ms, exit 28.93 / 3.65 ms respectively. One sample each. Earlier harness-only a8d72ec (default model, no matched settings fault) PTY / desktop CPU 0.01 / 0.00 s and RSS 45,552 / 72,224 KiB, also quiet. Endpoint RSS excludes descendants. Headless silence measures observer output, not internal draws. Active authority checks and idle monitoring remain enabled.

Extended process checks hold the stream open during a one-second observation. A counter advances at each terminal draw or desktop outer turn; the test observer writes only when semantic state changes. A sample gave 30 callbacks on each adapter (1,007 / 1,015 ms including the closing edit), 5,344 terminal bytes and no desktop observer bytes during the wait. CPU deltas 0.00 / 0.02 s, RSS 45,744 → 45,808 / 75,872 → 75,936 KiB. These are process observations, not GPU timings. Separate cases verify logout with an editable draft, interruption at Inspect, authority loss while awaiting mutation and rejection of a stale baseline. Both adapters preserve newer bytes. No extra request after Stop or authority loss.

## Why work decreased

Intermediate cuts used to recount every diagnostic field even though search consumed only whole-body cost with allowances and bytes. Search still tests the maximum cut and up to eight earlier cuts. The winner pays one extra full verification. The [ownership rules](context.md#ownership-and-invalidation) distinguish optional estimates from mandatory counts. At unchanged widths, repeated layout rewraps only the unstable suffix. Body width, heading width, details and destination changes invalidate the prefix. Multibyte status fit now uses terminal cells.

The 1,000-edit test without consumption measures 998 pending replacements + one invalidation at Revoke + one start. One notice moves behind Revoke. Peak pending draft 1,000 bytes in this run; over 1 MiB retains no preview text. In the held-count case, first result drains after supersession. One full-display delivery fails without blocking, then one publication succeeds. These are attempts, not two completed drafts. A mandatory job receives its own reply. Four hundred cursor and page moves cause no new admission. Count-cache stress reaches 147,456 charged bytes and clears on overflow. No bound on total RSS, history size, mandatory FIFO length or duration of a single tokenizer call.

## Historical verification map

| Gate | Test and observation | Limit |
|---|---|---|
| G0 | Clean parent: 138 package tests and 138 guarded, HTTPS 75, integrity 107, three frozen builds, launcher checks and standalone examples passed. | Local platform only. |
| G1 | Private identity, invalid factory and route tests, broken profile, trap and unbound probes, wrong CA (zero HTTP), redirect and relaunch. Refresh then discovery first in successful journeys. | Network restriction tested at two local ports, not a host traffic audit. |
| G2 | Queue steps on both adapters: slash, settings, skill toggle, draft, context, details, A then B and Stop. Switch case saves settings and returns five times; final request contains both expected prompts once. | Typed composition plus posted commit, not native IME. Not all conflict, account and pointer combinations run in both processes. |
| G3 | Direct review: six captures, separate Inspect, Denied then Completed, only second edit changes file. Desktop pointer regressions and 63/64/65 detail tests supplement processes. | Isolated UI positive path blocked. Native worker tests are separate. |
| G4 | Two hundred turns: reused rows equal fresh rows through unresolved calls, late replies, heading and body changes, details and replacement. Scroll anchor checked on growth. | Shared layout, not a streamed 200-turn pixel comparison. |
| G5 | Motion test covers 33 ms tick, eight seconds, review, jump, errors and destination. Review paused with no output. Watched idle detects unreadable then restored settings; wake preserves draft. | No separate internal draw, wake or active frame-time series. |
| G6 | Pressure tests cover held count, mandatory work, replacement, Revoke, closed and full channels and failed vocabulary. | Not an exhaustive interleaving or per-phase memory profile. |
| G7 | Full vs optimized plans near trigger, target and capacity; every eligible cut in 11-turn fixture checked against unsegmented count. Native recovery, guidance, retry and 12-body comparison remain required. | Local counts do not certify provider occupancy. |
| G8 | Matched probes above. CI checks deterministic invariants, bounded waits and complete series. | No calibrated timing gate, separate engine/render queue attribution or physical measurement. |

## Safety and historical limits

Shipping roots use LiveSession → serve_live. Only the private target selects Local → serve with fixture CA, fixed local routes and no browser. Worker re-entry precedes UI construction. The harness starts a numeric loopback listener and requires a denied second port and successful listener connection under inherited Seatbelt before exec. One uncredentialed probe accept is separate from HTTP counts. Browser launcher and /Users access denied. Temporary project, skill paths, HOME, app state, certificates and credentials are private. No trust installation. No public provider test.

The real nested worker profile returns `sandbox_apply: Operation not permitted` (worker probe exit 71). The interactive test requires StartupFailed, unchanged file and no Direct fallback. Do not weaken the outer profile. Foreground procedure documented but not run. Physical key repeat, mouse, system IME and display-scale changes remain unverified.

Historical M6 incident: three synthetic terminal attempts overrode setup before serve_live rebuilt the client. No loopback capture; outbound production traffic cannot be excluded. No real sign-in, account data or owner project used. Temporary detached launchers switched to explicit fixture trust and serve, captured seven local requests each and were reverted. A clean checkout does not undo historical edits or independently verify shell side effects. This remains experimental software: unaudited TLS and crypto, plaintext session records, platform-specific isolation and no crash guarantee.

Earlier work also edited and reverted M3 launchers, policy, M5 tokenizer placement and M6 probes. M7 included discarded implementation attempts, test-only mapping corrections, a temporary headless coordinate probe and reverted diagnostic output. Git status does not establish complete restoration of prior edits or shell effects. No system trust changes were needed for this rerun.
