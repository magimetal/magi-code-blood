# Frontend measurements and limits

Warm planning for 200 turns fell 27% in this workload. This measures local planning, not network latency or typing speed. Interactive Isolated approval remains blocked. Do not remove outbound restrictions to get a passing result.

## Method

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

## Interactive observations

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

## Verification map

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

## Safety and known blocker

Shipping roots use LiveSession → serve_live. Only the private target selects Local → serve with fixture CA, fixed local routes and no browser. Worker re-entry precedes UI construction. The harness starts a numeric loopback listener and requires a denied second port and successful listener connection under inherited Seatbelt before exec. One uncredentialed probe accept is separate from HTTP counts. Browser launcher and /Users access denied. Temporary project, skill paths, HOME, app state, certificates and credentials are private. No trust installation. No public provider test.

The real nested worker profile returns `sandbox_apply: Operation not permitted` (worker probe exit 71). The interactive test requires StartupFailed, unchanged file and no Direct fallback. Do not weaken the outer profile. Foreground procedure documented but not run. Physical key repeat, mouse, system IME and display-scale changes remain unverified.

Historical M6 incident: three synthetic terminal attempts overrode setup before serve_live rebuilt the client. No loopback capture; outbound production traffic cannot be excluded. No real sign-in, account data or owner project used. Temporary detached launchers switched to explicit fixture trust and serve, captured seven local requests each and were reverted. A clean checkout does not undo historical edits or independently verify shell side effects. This remains experimental software: unaudited TLS and crypto, plaintext session records, platform-specific isolation and no crash guarantee.
