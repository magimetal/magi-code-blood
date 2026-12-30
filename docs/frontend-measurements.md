# Frontend measurements and limits

## M15.5 integrated replay

[Integrated checks and package decisions](development.md#m155-integrated-review). A = e25c15f (before #113), B = 1f2d5f3 (merged #113), C = a498b8b (tool ownership follow-up). Apple M5 Pro, macOS 27.0.1 arm64, Blood 0.0.26, OpenSSL 4.1.1. Separate clean frozen release builds, warm caches, no concurrent builds. Background load varied. All inputs were synthetic.

**The large-message allocation savings reproduced.** Repeated the [pump probe](#ownership-probe) on A and B with 64 batches of 15 signals per shape. Six release runs per build agreed. For 64 KiB text, 2,112 allocations and 126,468,608 cumulative bytes fell to 192 and 624,128. Restart and 16-byte text took 192 and 624,128 on both. This measures only the pump, not rendering or delivery time.

### Paired timing

Used the [guarded stream recipe](#guarded-streaming-and-pressure) with 200 turns, 4,096 deltas and 61,200 answer bytes. Six alternating pairs per adapter in each column. Reversed means reversed checkout arguments, still subtracting A from the newer build by trial index and adapter. Values are median paired changes in ms except RSS. All 96 processes in the table completed.

| Adapter and measure | B minus A | Reversed | C minus A | Reversed |
| --- | ---: | ---: | ---: | ---: |
| Desktop longest inbox send | -0.672 | -0.576 | +1.354 | +0.232 |
| Desktop active edit | -0.015 | -0.286 | -0.186 | -0.011 |
| Desktop first answer | -0.025 | -0.039 | +0.047 | +0.012 |
| Desktop Enter to final fragment | +10.738 | -4.455 | -1.160 | +4.952 |
| Desktop whole-process CPU | -4.913 | -11.599 | +4.053 | +12.858 |
| Terminal longest inbox send | -0.006 | +0.074 | -0.058 | -0.357 |
| Terminal active edit | -0.036 | +0.006 | +0.008 | +0.027 |
| Terminal Enter to final fragment | -1.042 | +0.591 | -0.107 | -14.170 |
| Terminal end RSS (KiB) | +272 | +192 | +120 | +280 |

Desktop maximum send time rose in 6 of 12 B/A and 8 of 12 C/A pairs. The earlier 10 of 12 result didn't repeat consistently. Three B/B pairs differed by -2.490 to -0.838 ms. In three B then C pairs and six with reversed arguments, median C minus B was +0.024 and +0.927 ms for longest send, +0.978 and -0.620 ms for active edit. C changes tool code, not the stream pump. In six observer pairs on C, tracing changed median paired desktop whole-process CPU by -8.791 ms. These extra 72 processes all completed. Keep tracking the desktop tail. The spread and changed signs don't justify changing queue capacity or wake timing.

Terminal end RSS was higher in all 12 B/A pairs and 10 of 12 C/A pairs. The difference was already present after opening history and typing the draft, **before Enter**: +296 and +192 KiB B/A, +128 and +240 KiB C/A. Paired changes in RSS growth during submission were -56, -24, -32 and -24 KiB respectively. The extra 16 KiB in the executable text segment doesn't explain the full difference. No attribution to a particular allocation or evidence of a general speedup.

### Guarded journeys on C

Both adapters passed streaming, delayed consumption, three retained 4,096-event answers, pressure, pressure-exit, daily, phases, review, grant revocation, Stop at review and during work, queue, switch, recovery, isolated refusal and settled idle. Six foreground harness tests passed. Terminal / headless desktop observations:

- Delayed pump: longest worker send 50.234 / 49.079 ms. Input appeared before stream end. Across three retained answers, RSS rose from 45,584 to 47,936 / 73,104 to 79,792 KiB. History grew too.
- Pressure Stop through disconnect and editable draft: 0.48 / 33.64 ms. Paused-pump shutdown: 26.335 / 28.323 ms (expected terminal loss 1 / desktop Quit 0). Both reopened and continued.
- Three runs each, alternating daily and phases first. Median queued submission to fixture receipt: 3.280 / 49.340 ms daily and 53.603 / 47.169 ms with retry. The retry reused the body, dropped speculative text and didn't repeat the edit. Both finished with zero children. These intervals include Stop and dispatch.
- Empty, watched draft (five seconds), panel, persistent error and paused review each had zero ticks, wakes and draws. Authority checks continued at review. Negative controls detected one / two draws.

Both shipping launchers passed Seatbelt checks. Signed-out terminal startup and context controls passed. The signed-out desktop stayed up for four seconds before test termination, a process check only. Nested Seatbelt refused installation (71) with no Direct fallback. Native isolated edits passed separately. No live accounts, physical presentation, second machine or distribution sign-off. M15 acceptance stands. Independent physical checks remain under #52.

## M15.5 shared frontend cleanup

**The pump no longer copies large payloads twice.** Small inline deltas and Restart didn't allocate payload buffers on either build. The guarded stream didn't show a general CPU, latency or memory improvement.

A = e25c15f (main after #112), B = 770627f. Apple M5 Pro, macOS 27.0.1 arm64, Blood 0.0.26, magi_tokenizer 0.2.0. Separate clean checkouts, warm caches, frozen releases. No live provider or account.

### Ownership probe

In a disposable build, call the real pump with the shipping quiet observer, a test clock and no native wake. On A, use the adapters' original forwarding callback. Preload 15 identical signals in a 16-slot channel, close it, then pump synchronously into an empty 16-slot inbox. The initial tick and the signals fill all 16 slots. Drain and compare each payload with the seed. For the closed case, close the inbox before pumping and require it to stay empty.

Per-thread `std.perf` counters cover pump entry through return, including channel work but excluding fixture construction and drain. Six alternating release pairs after a short Restart warmup in each process. Counts were identical across runs of each build. Times are median totals in ms, not per message. The last column includes drain, comparison and drops of received beats.

| Signal | Count | Allocations A → B | Cumulative bytes A → B | Pump A → B | Pump + drain A → B |
|---|---:|---:|---:|---:|---:|
| 16-byte text | 15,000 | 3,000 → 3,000 | 9,752,000 → 9,752,000 | 2.397 → 2.299 | 2.882 → 2.780 |
| Restart | 15,000 | 3,000 → 3,000 | 9,752,000 → 9,752,000 | 2.413 → 2.329 | 2.882 → 2.793 |
| 64 KiB text | 960 | 2,112 → 192 | 126,468,608 → 624,128 | 2.735 → .151 | 3.992 → 1.424 |
| 64 KiB thought | 960 | 2,112 → 192 | 126,468,608 → 624,128 | 2.760 → .151 | 4.038 → 1.416 |
| Review, 64 KiB summary | 960 | 2,112 → 192 | 126,468,608 → 624,128 | 2.688 → .153 | 3.937 → 1.437 |
| Context, 64 × 1 KiB rows | 960 | 124,992 → 192 | 130,400,768 → 624,128 | 5.066 → .153 | 7.384 → 2.299 |
| Destination, 64 × 1 KiB messages | 960 | 124,992 → 192 | 141,214,208 → 624,128 | 5.386 → .152 | 7.824 → 2.466 |
| 64 KiB text, closed inbox | 960 | 2,112 → 192 | 126,468,608 → 624,128 | 2.398 → .230 | 2.402 → .234 |

Blood's buffer-copy counter fell from 1,920 to zero for each vector case. It reported zero even for the old string clones. In a separate `blood profile` run with `--release --alloc --heap-live`, the pump and callback each accounted for 2,880 direct string clones (180 MiB each). Neither site remained on B. Across the entire harness, including setup, cumulative allocations fell from 1,182.3 to 444.4 MiB, peak live heap from 1.3 to 1.2 MiB. Both ended with zero live bytes. The remaining channel allocations include moving queued items out of the closed input. These numbers don't measure Stage, native rendering or contention.

### Guarded streaming and pressure

Use the [M14 replay](development.md#m14-closeout-replay) with the revisions and pins above. Build interactive in both checkouts first. From B run `python3 -B scripts/probe-frontend.py --stream 4096 --processes 6 "$BASE" .`. T = terminal PTY, D = headless desktop draw. Each fresh process opens 200 turns and receives 61,200 answer bytes. Each edge drained all 4,097 updates including the thought. Observer byte counts measure traffic, not heap use.

Six alternating pairs per adapter. Medians in ms unless noted. Δ pairs B minus A by trial, not by output order. To check the higher desktop CPU and terminal RSS, run three same-build pairs (B/B), then six more with the checkout arguments reversed. The last column still reports B minus A. All 60 processes completed.

| Measure | T A → B | D A → B | Paired Δ T / D | Reversed Δ T / D |
|---|---:|---:|---:|---:|
| Submit interval CPU | 95 → 100 | 210 → 240 | +5 / +25 | −15 / +5 |
| Whole-process CPU | 189.67 → 191.47 | 345.27 → 389.42 | −4.43 / +25.10 | −25.37 / +11.29 |
| First answer | .241 → .226 | .230 → .258 | −.009 / +.014 | +.036 / +.034 |
| Active edit | .348 → .371 | 2.694 → 2.728 | +.035 / +.190 | +.016 / +.071 |
| Enter to final fragment | 1118.85 → 1116.54 | 1107.62 → 1102.87 | +6.31 / −3.55 | −8.77 / −5.23 |
| Longest inbox send | .497 → .493 | 4.825 → 6.262 | +.021 / +.811 | −.098 / +1.001 |
| End RSS, KiB | 46,360 → 46,568 | 78,112 → 78,656 | +136 / +392 | +64 / +32 |
| Peak RSS, KiB | 46,400 → 46,616 | 78,224 → 78,688 | +184 / +304 | +80 / +56 |

First text, median ms: Decode to Forward was .007 → .007 T and .0115 → .0095 D. Forward to Receive was .0125 → .010 T and .026 → .0275 D. In the separate slow run on B, holding Forward until the Unicode edit pushed the longest worker send to 78.715 ms T and 55.001 ms D. Both edits appeared before the stream ended.

Desktop's longest inbox send increased in 10 of 12 pairs. Active edits were slower in 9 of 12 desktop pairs. First-series edit maxima rose .403 → .452 T and 2.825 → 3.038 D. The three B/B desktop differences ranged from −1.743 to +1.649 ms for longest send, −.037 to +.218 ms for active edit and −50 to +70 ms for submit CPU. Terminal end RSS rose in all six initial pairs, but B/B ranged from −384 to +512 KiB. The cause is unresolved. Neither adapter measures physical presentation.

One pressure run per build: Stop through pump release, loopback disconnect and editable draft took .45 → 1.22 ms T and 33.41 → 35.24 ms D. Both journals showed Cancelled then Done. With the pump held at exit, terminal loss (status 1) took 26.947 → 1.706 ms and desktop Quit (0) took 32.152 → 35.496 ms. Both reopened and continued. Single samples don't establish a speed change. The full-inbox test separately checks direct cancellation and draining after close. On both builds, settled empty, watched draft and panel intervals had zero ticks, wakes and draws. On B the review pause also had zero of each while authority checks continued.

## M14 closeout after PR 93

**Keep the layout change. Leave scheduling, cancellation and buffering alone.** Local planning took tenths of a millisecond in the small daily task. The script child took about 10 ms to make its first host call. Review dominated the elapsed time. The largest delay, about two seconds per desktop decision, came from waiting for a headless turn to return after drawing. It did not measure the time to draw the proposal.

[Replay](development.md#m14-closeout-replay) · [#57](https://github.com/magimetal/magi-code-blood/issues/57) · [#39](https://github.com/magimetal/magi-code-blood/issues/39). The earlier section below records #93's **different baseline** and the profile that justified reusing completed Unicode lines. This comparison starts with that work already on main.

- A: e1a71b995d85c5441a64cfdffffcb52c5549c9e3, fetched main. B: 4f05d4d1a4b1da17b890baa82e124b19c2d5535d. Original retry series driver: c6ac021e4d423fd16f9bf4c11d3acd06f9715ee1, same binaries. Separate release outputs, same locked inputs. Blood 0.0.25 e480e909, magi_tokenizer 0.2.0, OpenSSL 4.1.1, default CPU and threads. Existing developer caches, no flush or concurrent build during trials.
- Apple M5 Pro, 18 CPUs, 64 GiB, arm64 macOS 27.0.1 (26A434). Load 9.35/7.51/5.53 before the stream series. Background load not controlled. Each pair alternated order by index. No discarded cold launches or failed pairs.
- T = 120×40 xterm-256color PTY bytes. D = headless 980×720 logical units, matching visible rows in draw. Neither proves physical display. Unless noted, cells are **minimum / median / slowest, milliseconds**, not percentiles. Paired changes use each B minus its own A.

### Queued dispatch and shutdown recheck

Review follow-up on 78f205ce5b8c7eac13974e0ddfff26cc899f61b3, same host and inputs as above. Three fresh runs of each journey per adapter, alternating daily and phases first. Initial load 2.01/4.41/4.77. All 12 completed. No competing builds or exclusions. These are additional samples, not replacements for the earlier phase tables.

| Interval (ms, min / median / max) | Terminal | Headless desktop |
|---|---:|---:|
| Daily: queued submission to fixture receipt | 54.143/54.267/54.294 | 20.789/31.778/39.772 |
| Daily: Stop to driver observation | 54.19/54.22/54.29 | 20.73/31.91/39.81 |
| Phases: queued submission to fixture receipt | 3.676/4.820/4.939 | 23.276/30.424/31.999 |
| Phases: Stop to driver observation | 3.55/4.71/4.82 | 23.16/30.29/31.88 |
| Phases: queued Enter handler to worker admission | 2.006/3.060/3.093 | 20.894/27.951/29.559 |

The new interval starts just before the driver sends **after plus Return** while the shell is running. It ends when the HTTPS handler reads the full matching request. Both endpoints use Python monotonic time. It includes the wait for queued state, Stop, cancellation, planning and dispatch. The separate Stop span ends later, when the driver observes the capture. Admission uses Blood Clock. Do not subtract the three intervals. The terminal daily and phases medians differ by about 49 ms. These short runs do not isolate why or show a speedup.

The fixture checks the session, model, prior input, long call and result, and the exact final user item. It rejects missing, duplicate, premature and crossed samples. Both retry texts must reach the adapter before their respective tails. Restart must leave the model after backoff and before attempt two. Its forwarding may overlap attempt two. Six invalid synthetic histories passed the earlier validator and now fail. A valid overlap passes. This gap did not establish errors in the earlier timings.

With initial session delivery delayed 500 ms in a detached diagnostic checkout, the reviewed driver (47d15d469bb4577e8835718ff7bfec97237f2d74) timed out on both relaunches with no follow-up request. The corrected driver waits for the **specific journal row and selection in one frame**. Both adapters passed with the same delay at index zero and behind a newer neighbor. No delay ships. After a normal rebuild, pressure-exit took 21.724 ms T and 28.817 ms D (one each). The original process group was gone before emergency cleanup, and both journals reopened for a healthy turn. This check cannot detect a descendant that left the group.

### Where the daily task waits

Three fresh guarded processes per adapter, all six complete. Each sends check, hold and after. Direct + Supervised, GPT-5.5, default tier. The first script checks a shell failure and reads the same file three times. The next two change old to new and check it with grep. The fourth script runs a long shell. Enqueue after, Stop the shell and type again. Each step still requires the expected review, file, result, journal and request. Only the fixture records times and scalar markers.

| Interval | n each | T | D |
|---|---:|---:|---:|
| Enter handler through actual enqueue | 9 | .003/.004/.005 | .006/.009/.020 |
| First Enter to worker admission | 3 | .032/.044/.049 | .041/.041/.050 |
| Build turn instructions | 9 | .021/.027/.048 | .035/.039/.078 |
| Mandatory plan | 18 | .085/.104/.361 | .080/.138/.773 |
| Project selected history | 18 | .002/.002/.004 | .002/.004/.008 |
| Serialize body once | 18 | .003/.005/.017 | .003/.005/.021 |
| Local identity and token lookup | 18 | .009/.011/.013 | .010/.013/.029 |
| First Enter to last request write | 3 | 1.499/1.552/1.587 | 1.540/1.553/1.572 |
| Script spawn call | 12 | .147/.174/.289 | .164/.211/.720 |
| Spawn return to first host call | 12 | 8.792/9.783/10.692 | 8.822/10.433/21.655 |
| Review offer to observed approval | 12 | 40.27/41.11/41.16 | 2010.55/2013.53/2052.53 |
| Of that, review draw to turn acknowledgement | 12 D | n/a | 2004.65/2007.95/2009.79 |
| Driver decision after acknowledgement | 12 | .005/.036/.127 | .012/.050/.291 |
| Shell spawn call | 9 | .178/.249/.353 | .197/.301/1.113 |
| Failing shell, including spawn | 3 | 2.566/2.888/2.955 | 3.018/6.252/9.527 |
| First read | 3 | .037/.040/.047 | .043/.087/.100 |
| Edit execution after approval | 3 | 1.199/1.314/1.716 | 2.006/2.555/3.640 |
| Of that, replace through confirmed completion | 3 | .288/.349/.464 | .458/.465/.494 |
| Local test, including spawn | 3 | 5.019/5.597/5.814 | 4.974/5.843/13.677 |
| Journal append per event | 123 | .015/.032/.286 | .015/.045/.560 |
| Script return to saved result | 12 | .026/.036/.054 | .026/.053/.146 |
| Saved result to adapter receipt | 12 | .015/.020/.035 | .110/1.146/1.969 |
| First Enter through worker execution | 3 | 295.57/296.77/297.23 | 6249.80/6266.62/6293.27 |
| Check through counted idle, driver | 3 | 296.43/297.90/298.13 | 6287.60/6327.65/6338.84 |
| Queued Enter to admission behind the shell | 3 | 2.13/3.38/4.07 | 33.34/38.73/43.42 |
| Stop to queued request observed | 3 | 3.73/5.14/5.75 | 35.39/40.49/45.18 |
| Next edit to idle with caret | 3 | .48/.51/.52 | 63.52/64.98/65.02 |

Don't add overlapping rows. Enter brackets Stage.press only when waiting increases. Admission is the worker's Send case, not preview Enqueue/Start. The consumer can run before the handler returns. Planning includes the local count. Spawn is Blood's spawn_io around the OS call. Bootstrap includes exec, interpreter initialization, script setup and IPC, not just kernel time. Execution times exclude the decision and journal. Replacement includes the write and its success checks. Journal covers encoding and append through close, **not fsync**. Worker execution ends before timer join. Ready means the driver observed a matching idle state and a fresh edit, not just an open socket.

The driver approves immediately after the turn fence, apart from local checks. A person could wait indefinitely. The worker checks the gate in 40 ms slices. On desktop, Blood's Runner.next draws and then polls before returning. Review suspends animation, so the harness can wait for the idle poll while the harness itself withholds input. A diagnostic headless-only set_idle_wait_ms(100) moved four gaps to 105.42–109.69 ms (median 107.09). Restored the default. Never approve on the draw alone.

### Attempts after the edit

Six logical requests per process. Request four contains the test result. Its first attempt emits A14lost, waits for its frame, then returns the existing server_error signal. Its second emits A14first and completes after its own frame. The fixture sends headers first and waits 30 ms before each text write. Both paths use the verified TLS implementation and existing retry loop. One serial worker, exactly seven attempts, six different bodies, byte equality on the retry and exactly six accepted usage tuples. The three edges see lengths 7, 0 (Restart), 8 in order. No speculative text from the failed attempt appears in history or later requests. One edit, no replay. The separate selective control checked byte-identical post-edit retry and a reduced follow-up (6,428 / 11,791 / 40,428 bytes reduced / selected / full). Terminal refusal after edit, DNS, TCP, backoff cancellation and explicit deadlines passed separately.

| Interval | n each | T | D |
|---|---:|---:|---:|
| HTTP preparation | 21 | .003/.004/.006 | .003/.005/.016 |
| Prepared to dial | 21 | .003/.004/.005 | .004/.004/.014 |
| Connect start to TLS start | 21 | .136/.161/.190 | .140/.176/.313 |
| TLS start through handshake | 21 | .696/.746/.990 | .713/.814/2.938 |
| Handshake to last successful write | 21 | .032/.038/.049 | .033/.043/.137 |
| Write to first nonempty TLS read, other requests | 15 | .334/.366/.408 | .314/.426/.720 |
| Other attempts through acceptance | 15 | 1.324/1.381/1.494 | 1.299/1.477/2.914 |
| 4.1 write to first data | 3 | .426/.434/.454 | .369/.415/.951 |
| 4.1 server receipt to text write | 3 | 35.07/35.09/35.09 | 30.25/31.14/35.07 |
| 4.1 first data to decoded text | 3 | 35.09/35.10/35.13 | 30.19/31.16/35.08 |
| 4.1 text write to visible proxy | 3 | .242/.249/.311 | .168/.171/.354 |
| 4.1 attempt through failure | 3 | 36.70/36.74/36.98 | 32.81/33.52/36.59 |
| Cancellable backoff (fixture sets 50 ms) | 3 | 51.01/51.02/51.03 | 51.01/51.02/51.02 |
| Backoff end to next attempt | 3 | .049/.053/.057 | .052/.072/.180 |
| 4.2 write to first data | 3 | .371/.426/.450 | .296/.365/.721 |
| 4.2 server receipt to text write | 3 | 33.80/33.92/34.23 | 30.88/35.05/35.12 |
| 4.2 first data to decoded text | 3 | 33.91/33.95/34.25 | 30.90/35.08/35.16 |
| 4.2 decoded to model send boundary | 3 | .002/.002/.003 | .001/.004/.010 |
| 4.2 model to pump | 3 | .012/.013/.014 | .011/.012/.023 |
| 4.2 pump to adapter | 3 | .008/.009/.011 | .013/.026/.037 |
| 4.2 text write to visible proxy | 3 | .239/.283/.304 | .160/.176/.334 |
| 4.2 attempt through acceptance | 3 | 35.51/35.75/36.29 | 32.67/36.52/39.86 |

First data can be headers. Connect includes local socket setup, TLS includes OpenSSL verification, and writes measure return to the client, not delivery on the wire. Blood Clock measures internal spans. Python monotonic measures receipt, fixture holds, PTY reads and desktop paint notifications. No subtraction across clock epochs. The fixture and scheduler explain most of the text wait. The two visible samples deliberately gate the server. No live-provider speed inference.

### Streams and observation cost

Same M14 seed and pacing as [#93](#daily-performance-2026-12-28). Page two past 51 neighbors, 200 closed turns, 36,464 identical request bytes within each series, 4,096 text events, 61,200 answer bytes. Six pairs per adapter A/B, three B/B and six quiet/traced B. All 60 guarded processes passed. Parent CPU in this table is the submit-to-counted ps sample (10 ms resolution). First answer starts at the server text write, not Enter.

| Interval | A | B | Median paired change |
|---|---:|---:|---:|
| T launch to usable key | 133.01/135.38/136.49 | 132.08/136.09/145.57 | +.45 |
| D launch to usable key | 162.59/167.53/253.01 | 163.33/166.26/168.83 | −2.73 |
| T Enter to fixture receipt | 1.64/1.81/1.99 | 1.76/1.82/2.25 | +.01 |
| D Enter to fixture receipt | 1.96/2.17/2.83 | 2.12/2.29/2.83 | +.025 |
| T first answer | .243/.277/.299 | .258/.297/.336 | +.042 |
| D first answer | .186/.208/.272 | .186/.235/.320 | −.005 |
| T active edit | .180/.200/.212 | .220/.244/.326 | +.045 |
| D active edit | 1.083/2.164/2.501 | 1.236/2.260/3.638 | +.051 |
| T live layout total | 2.11/3.51/4.46 | 1.41/2.69/4.47 | −.44 |
| D live layout total | 2.46/5.05/7.06 | 5.06/6.33/6.67 | +1.23 |
| T parent CPU | 60/95/120 | 40/75/120 | −20 |
| D parent CPU | 100/195/240 | 180/215/240 | +10 |
| T end RSS KiB | 46128/46328/46576 | 46112/46384/46656 | −16 |
| D end RSS KiB | 76896/77488/77952 | 77520/77720/77872 | +64 |
| T peak RSS KiB | 46144/46344/46592 | 46128/46400/46672 | −16 |
| D peak RSS KiB | 76912/77488/77952 | 77536/77736/77872 | +88 |

**Observer control.** Same B binary with pulse accounting off, then on, alternating. Keep the guard, fixture, state callbacks, D row checks and independent T bytes on both sides. These are paired differences, not absolute shipping costs. Whole-process wait4 CPU includes guard startup, setup and cleanup. Stderr includes state markers. The quiet side must produce no pulse or edge records.

| Traced minus quiet | T min/median/max | D min/median/max |
|---|---:|---:|
| Whole-process CPU | −21.39/+5.34/+33.29 | −10.74/+21.26/+127.84 |
| Submit interval CPU | 0/+10/+30 | −10/+20/+140 |
| Stderr bytes | 37518/38278.5/39678 | 39990/40893.5/41820 |
| Peak RSS KiB | −544/−112/+192 | −240/+176/+1008 |
| First answer | −.872/−.018/+.091 | −.074/+.007/+.029 |
| Active edit | −.121/+.043/+.072 | −.654/+.410/+1.395 |
| Enter to last fragment | −43.69/−17.61/−1.45 | −22.17/−19.24/+6.79 |

A release microprobe ran 20,485 clock and mutex observations (five per update) in .355 ms with zero Blood heap allocations on one thread. One Layout line took two allocations, 128 bytes. This excludes contention, OS buffers, the Python reader and frame assembly. The full control captures their scheduling effects, not the driver's CPU. Don't subtract one constant from measured latencies or apply this overhead to the separate TLS trace.

The T edit slowed in all six pairs. The observer-only median was similar but A also has observers. This does not establish the cause or a shipping regression. D showed a slower edit maximum and more layout time. B/B alone gave paired edit changes −2.01/−1.72/−.76 ms D and −.027/0/+.032 T. D B/B included a 4.135 ms first answer and 1,192 ms final fragment. A separate 1,024-event pilot had a 35.916 ms D edit alongside a 35.97 ms longest send. That tail warrants continued measurement, not a drain change. B/B end RSS changes reached 688 KiB T and 1,040 KiB D in magnitude, larger than the A/B medians. No consistent memory win or attribution to the three line-reuse fields.

One repeat each, parent KiB before and after three retained answers: T 45360/46608/47248/47648, D 73456/77744/78592/78944. This adds history, not fixed-state leakage. At 16 and 1,024 events, two and 200 turns, one per cell, the same shorter answer passed in all eight processes. Active edits .233–.324 T and 2.22–2.51 D. One delayed pump each reached 18 outstanding signal updates and 270/272 bytes, longest sends 69.59/63.48 ms. The queues still have 16 slots plus in-flight work.

**Shipping control.** Four alternating context-probe and signed-out PTY pairs, no missing rows. Median/max only from this older collector. Warm plan, 24 per size A → B: two turns .434/.477 → .445/.491, 40 turns 1.049/1.111 → 1.038/1.143, 200 turns 13.436/14.450 → 13.218/14.340. PTY login 6.43/205.46 → 6.23/7.79, count 41.47/250.21 → 41.17/45.79. These markers are not usable input. The known combined-read limitation (#89) still applies. The guarded launch also includes Python, Seatbelt and a connection probe. No shipping desktop startup estimate from headless timing. Both shipping launchers passed Seatbelt checks.

### Stop, revocation and shutdown

Four alternating integrity pairs per row. The older control driver switched a module variable but Python had already bound the actor's default executable. The revised driver passes the executable explicitly, including the seed and writer. Do not treat the old paired revoke numbers as proof of a revision difference.

| After two seconds at review | A | B |
|---|---:|---:|
| Stop | .98/1.73/3.06 | .87/2.21/2.61 |
| Stop, 256 neighbors | .72/1.07/1.72 | .92/2.08/2.31 |
| Revoke | 6.99/8.19/13.87 | 8.48/9.96/11.05 |
| Revoke, 256 neighbors | 33.93/38.14/48.67 | 29.23/29.58/31.83 |

On B, start the writer 0, 10, 20 or 30 ms after observing the first successful review check (three each). Median revoke elapsed fell 41.65/29.16/16.70/9.19 ordinary and 41.93/30.15/16.94/6.90 with neighbors. Across 12 each, writer acknowledgement .28/.39/.56 vs 1.17/1.39/1.78, final invalidating check including login observation and settings .064/.114/.175 vs .296/.343/.404. No intervening successful check. Neighbor settings cost time but **poll phase** explains a roughly 40 ms swing even without neighbors. No competing credential writer in this sweep. Separate held-writer deadline controls passed. Don't shorten the poll or skip authority checks.

One Stop per shape and adapter. Network withholding: journal / editable / next receipt 3.97/4.35/8.52 T and 40.36/42.98/51.18 D. Held review: dismissal / editable / next receipt .78/.95/2.43 and 34.73/38.45/46.03. Pump pressure: cancellation to disconnect and editable .71/34.25. Parent FDs 12 → 11 T, 8 → 7 D, no children. Daily held shell had two children then none, no late file. Recovered FDs 11/7, same as before the shell.

Shutdown is a separate case. Send a complete finite response with an unaccepted edit behind 128 text events. Hold Forward 66 through Decode 83. Close the PTY master or post desktop Quit. Only after engine and inbox closure does the fixture release the pump. Require release before watchdog, both task joins, successful save, cancelled journal without speculative facts or usage, unchanged file, no child or stale review, then reopen that session, authorize and finish a healthy request. Dedicated and shared-state runs: T 1.27 and 23.70 ms (expected terminal loss, status 1), D 28.81 and 28.64 ms (status 0). This checks graceful cleanup with blocked forwarding, not forced process death or a child already executing during shutdown.

### Idle and failed experiments

On clean A a normal terminal interval passed. Forcing the observer descriptor ahead of the second PTY diff reproduced **busy panel**, zero draws and 1,966 bytes (1,024 + 942). The turn callback runs inside draw before the runtime flushes. Waiting for the last changed cells of the counted footer at the fixed dimensions passed that same ordering. This is a driver correction, not a product idle improvement. No change to Watch, quiet duration, zero-output rule or negative controls.

One B idle journey each, nine seconds to settle. Empty 2.2 s, draft 5 s, panel 3 s. Start and end KiB identical: T 44880, 45136, 45152 and D 72624, 72704, 72912. CPU rounded to zero. Both panels had one Watch, zero draws and zero non-observer bytes. The deliberate no-op cursor detected one T and two D draws. The first long A idle driver and a diagnostic run hit external command limits after the panel, not a passing full baseline. The first 100 ms desktop diagnostic missed queued submission after child startup. The driver now waits for review dismissal as well as the PID before typing. Early retry trials used EOF, not the final explicit error behind the frame barrier. None of those pilots enter the tables. No public traffic, real account, physical window, second host, allocator-wide bound or nested positive isolation result. The host refused nested sandbox installation (71).

## Daily performance 2026-12-28

**Keep the completed lines.** During a 61 KB response the terminal and desktop each handed roughly 8 MB of growing text to layout. The terminal spent a median 164 ms laying it out, the desktop 144 ms. Reusing lines cut those totals to 5 and 7 ms. Both processes used less CPU in every pair. The fixture still took about a second to deliver the answer. No general speedup in typing, startup or delivery follows from this result.

[Replay and field definitions](development.md#daily-performance-replay) · [#57](https://github.com/magimetal/magi-code-blood/issues/57) · [#39](https://github.com/magimetal/magi-code-blood/issues/39). Apple M5 Pro, 64 GiB, arm64 macOS 27.0.1 (26A434), power mode 0, initial load 2.30/2.24/2.58. Blood 0.0.25 e480e909, default threads and CPU, OpenSSL 4.1.1, magi_tokenizer 0.2.0, same lock, grants and frozen releases. No cache flush or concurrent builds. Existing developer machine, not a clean installation. No second host or distribution result (#18, #27).

- Main after #90: d2044aff992009ba89aba237bb419d9b6527a186. Built and ran before adding markers. T = xterm-256color PTY 120×40. D = headless desktop, initial 980×720 logical units, no physical scale. Guarded processes use the real client and a disposable HTTPS provider, not shipping credentials.
- A = 0aec12ee16596979643519b455e61200d610408e, measurement baseline. B = 1a4903c50ea7430f6e02f9dd56ab34782db7fd61. Only the layout change at 5ec8f0cd65eb7462e8d0568bdf8d089ebbc444aa affects this path. The later review marker requires an active decision. Both sides use B's driver. No timing gate in CI.
- Seed M14, 51 newer neighbors, 200 closed user/assistant turns, GPT-5.5 high, default tier, Verified only, Direct. Explicit sharing before Enter. Same 36,464-byte request within the paired run. One thought, 4,096 text events across 64 blocks, message and completion. 61,200 answer bytes, 366,480 SSE body bytes. Transport writes aren't reads. Split a write inside 東. Wait 30 ms after the thought, wait for first text visibility, then 40 ms after block one and 12 ms after subsequent blocks. Type 鍵 after block five. Check active input, caret, exact journal prefix and answer, one usage, Done, no extra HTTP and clean exit.

### Matched releases

Ten fresh-process pairs per adapter, alternating AB then BA, all 40 complete. Min / median / max in ms unless noted. Delta is median paired B minus A. No percentile extrapolation. CPU is parent process time sampled by ps (10 ms granularity), including work between submit and completed counted state. Peak from wait4 in bytes, excluding driver and descendants.

| Adapter and interval | A | B | Delta | Decision |
|---|---:|---:|---:|---|
| T live window total | 132.29 / 163.82 / 207.72 | 4.23 / 4.75 / 5.38 | −159.46 | Keep |
| D live arrange total | 130.35 / 144.34 / 167.83 | 4.67 / 6.56 / 6.96 | −137.63 | Keep |
| T CPU | 230 / 275 / 340 | 110 / 125 / 130 | −150 | Less work |
| D CPU | 320 / 355 / 400 | 200 / 245 / 250 | −120 | Less work |
| T first write → visible | .214 / .276 / .347 | .195 / .264 / .595 | −.021 | Slower maximum |
| D first write → visible | .217 / .255 / .307 | .216 / .248 / .331 | −.009 | No claim |
| T active edit → visible | .297 / .432 / .473 | .269 / .336 / .373 | −.085 | Small |
| D active edit → visible | 1.98 / 2.86 / 3.13 | 2.06 / 2.74 / 4.27 | +.11 | Slower in six pairs |
| T Enter → final fragment | 959 / 979 / 988 | 963 / 978 / 995 | +.49 | Paced |
| D Enter → final fragment | 964 / 978 / 996 | 957 / 977 / 988 | −6.79 | Paced |
| T longest growing layout gap | 14.46 / 14.64 / 14.94 | 14.68 / 14.87 / 19.34 | +.18 | Investigate if recurrent |
| D longest growing layout gap | 14.96 / 22.15 / 23.80 | 15.36 / 21.83 / 23.28 | −.46 | No drain change |
| T end RSS, KiB | 46176 / 46432 / 46512 | 46416 / 46560 / 46592 | +104 | No memory win |
| D end RSS, KiB | 77200 / 77728 / 77936 | 77408 / 77864 / 78096 | +216 | No memory win |

A/A, three pairs per adapter, 12/12 complete. Layout delta min/median/max −2.38/+1.20/+52.78 T and −1.34/+1.48/+9.18 D. CPU 0/0/+90 T and 0/+10/+30 D. Even the smallest A/B layout savings (127.38 T, 124.64 D) exceeded that variation. Earlier ten pairs against 5ec8f0c, 40/40 complete, gave median layout deltas −178.74/−123.93 and CPU −185/−100. D edit delta then went the other way (−.50). Don't optimize scheduling from that evidence.

Peak bytes median / max: T 47,562,752 / 47,644,672 → 47,693,824 / 47,726,592. D 79,593,472 / 79,806,464 → 79,732,736 / 80,003,072. One B repeat run each: before stream, after one, two and three answers T 45264/46336/46912/47312 KiB, D 73392/77792/78624/79024 KiB. Peaks 48,463,872 and 80,920,576 bytes. Warm submit → journal and counted state 1005/1012 and 1066/1035 ms. These retain more history each time, not a leak test.

### Attribution and controls

The pure Blood profile grew four transcripts by 256 Unicode and fenced-code parts each. Six runs after one warmup: 151.05 → 4.24 ms median, 791.6k → 8.3k allocations. Only 16 baseline samples mapped, including grapheme lookup and cluster width. Candidate too short for a readable line sample. No worker allocation inference. The existing block counter missed this work. On A the median offered live bytes including thought were 7,607,019 / 7,855,254. B sees similar input but keeps an offset, row boundary and fence bit, not another transcript. A newline inside trimmed prose seals a line. The last line can still gain whitespace, a combining mark or a closing fence. Change of width, details, thought, restart or settlement invalidates reuse. Unresolved cards and a single long line can still be expensive. The committed message gets ordinary layout. D median of worst live arrangements rose 1.23 → 1.51 ms. Undo the optimization independently by reverting 5ec8f0c.

Unmodified first experiment, then B diagnostics, one per cell per side. Same 15,312 answer bytes; 32,448 / 91,920 SSE bytes. Main used 12 ms after the first block, before the visibility barrier and split-write control. Not a matched speed comparison. D on main only reported semantic state, **not** paint. All eight per revision completed. Main T first answer .22–.30 ms and edit .35–.41 ms. Main D edit to state 2.09–3.76 ms. Main CPU T/D at 200 turns 20/50 → 40/70 ms as events rose. The additional events cost CPU even without a longer answer. New observer overhead isn't isolated; take the A/B results as instrumented, not quiet shipping latency.

| B history / text events | T answer / edit ms | D answer / edit ms | CPU T / D ms |
|---|---:|---:|---:|
| 2 / 16 | .227 / .316 | .199 / 2.886 | 20 / 50 |
| 2 / 1024 | .244 / .355 | .304 / 2.808 | 30 / 70 |
| 200 / 16 | .275 / .313 | .227 / 4.549 | 20 / 50 |
| 200 / 1024 | .185 / .351 | .232 / 2.362 | 30 / 60 |

Python monotonic times include observation and scheduling. PTY markers come from the terminal stream alone. D checks visible assistant rows and prompt rows inside the draw callback, not the outer turn. Neither measures pixels or IME (#52). First answer excludes the thought and connection. Final fragment is not journal completion. Layout intervals use Blood Clock only: T window, D arrangement before drawing. Gaps compare adjacent layouts with increasing text, not guaranteed network availability. Markers and mutex accounting cost work. No new production I/O. No subtraction across clock epochs.

The model callback observes decoded updates. Each edge counts logical bytes from before send until receiver observation, including up to one sender and one receiver outside 16 slots. Only Stream, not ticks or other signals. High water reached 18 updates, about 272 bytes for these small deltas. Longest send intervals include scheduling, observation and deliberate holds, not pure channel sleep. A → B medians of maxima, signals/inbox: T 1.95/1.99 → .58/.58 ms, D 6.72/6.79 → 5.40/6.66. First text callback → pump → UI medians on B .011/.011 T and .016/.027 D. Both edges drain to zero for completed streams.

Slow replay paused the pump on text 65 until the edit. One run each, T/D longest signal send 50.19/46.13 ms, edit visible .19/.25 ms. Both observed a seventeenth outstanding signal and released without watchdog help. Separate pressure cancellation sent Stop and a release edit together. Disconnect and editable state .45/37.59 ms. Parent descriptors at pressure → after successful next turn 12 → 11 / 8 → 7, no children. No abandoned output or usage. With the provider instead withholding data, Stop → journal / editable / next capture 51.98/53.07/58.92 T and 39.39/41.29/48.99 D. Held inspection → dismissal / editable / next capture .84/1.02/2.60 and 34.71/39.13/47.45. One each. Separate HTTPS dial stop, shutdown, backoff and deadline controls passed, as did explicit control deadlines.

### Starting, reopening and working

Guarded series above, B median / max ms (A median in parentheses). Launch includes Seatbelt and Python guard. First usable means a fresh K14type appeared with the caret checked, not just a login banner. Count is the first observed counted state and can follow input.

| Phase | T | D |
|---|---:|---:|
| Launch → Draw | 130.27 / 133.95 (130.16) | 155.85 / 160.27 (153.72) |
| Launch → usable | 131.07 / 134.74 (131.04) | 178.17 / 183.72 (176.17) |
| Launch → count | 160.20 / 164.48 (160.35) | 237.36 / 241.95 (235.61) |
| First key → visible | 1.30 / 1.41 (1.39) | 8.25 / 9.56 (8.25) |
| Page two | .38 / .39 (.38) | 23.86 / 25.97 (23.42) |
| Open → local history | .28 / .29 (.29) | 31.27 / 32.33 (31.18) |
| Draft → caret | .08 / .10 (.08) | 2.55 / 2.99 (2.74) |
| Enter → provider receipt | 1.58 / 1.69 (1.59) | 2.95 / 3.13 (2.94) |
| Mandatory plan | .225 / .238 (.234) | .396 / .414 (.388) |

Picker opens in .18/2.04 ms median. Page and select, not a text filter. Main and 5ec8f0c context probe: ten alternating processes each, 42 series each, 60 warm iterations per size. Warm plan median / max 2 turns .467/.520 → .464/.586, 40 turns 1.024/1.070 → 1.033/1.131, 200 turns 13.10/13.38 → 13.17/13.70. First 200-turn plan 21.44/22.03 → 21.61/22.64. Same actor across sizes. Candidate warm 200 projection/reference/components/draft tail/changed result medians .216/1.594/3.670/.163/3.688 ms. Separate paste probe queued 1 MiB at the bound and zero above it. No change to counting or cancellation policy. All 20 shipping PTYs completed, but #89 still loses a combined login and count read. Injected combined, stale and missing reads failed at count, fragmented reads advanced. Exclude this shipping startup comparison.

One guarded daily journey per adapter. A shell exit 1 and three reads returned successfully as a script. Then one supervised old → new edit and a passing shell test. Four approvals including the later long shell. T submit to first review 11.59 ms, approval to edit review 56.83, then 54.25 to test review and 50.51 to counted completion. D 2020.66, 2055.60, 2045.00 and 76.04. **The headless acknowledgement lagged the first three review draws by 2008.45, 2008.37 and 2006.38 ms.** The harness waits for that turn before approving. Do not count this as child time or relax the stale-input guard. No physical-window conclusion.

During the long shell, enqueue → waiting state .19/.30 ms. Stop → queued request 6.76/48.37 ms. Next edit → counted idle .34/61.46 ms. Exact user order, cancelled shell, no late file or surviving shell. Numeric parent descriptors before / saved / shell / recovered T 10/11/15/11, D 6/7/11/7. Child counts 0/0/2/0 each. lsof, pgrep and ps snapshots are outside these step times, not continuous peaks.

Idle after nine seconds, one five-second draft window plus 2.2 s empty and 3 s inspector per adapter. No ticks, wakes, draws or jobs. Monitoring continued. Draft RSS remained 45232 / 72736 KiB, panel 45280 / 72912. CPU rounded to zero; in a separate 15 s draft sample D used .01 s. Real settings invalidation and restoration delivered once. The earlier 15 s journey failed at the D panel due to 236 non-pulse bytes despite zero draws. Now require the counted draft and watch before sampling.

Controls, main vs candidate, four alternating pairs, two-second review hold excluded. Median / max ms. Ordinary Stop 2.37/2.64 → 2.37/2.41, 256 neighbors 2.56/2.62 → 2.35/2.43. Revoke 11.70/14.74 → 11.04/13.01, 256 neighbors 48.16/48.89 → 27.16/45.54. The spike recurred on both sides. Writer acknowledgement took 1.29–1.63 ordinary and 4.73–5.52 ms with neighbors. The remaining spread is consistent with the 40 ms review check slice. No isolated credential or filesystem attribution. Leave polling intact.

Fresh selective HTTPS control (bytes / ordinary / adjusted): reduced 6428/1363/2403, event 10 only 11791/3336/4376, full 40428/10504/11544. Exact substitutions, diagnostic preserved, event 15 still omitted for selective. One edit for each expanded request, none reduced. Undo and offline inspection had no effects. Post-tool transient retry reused the request, with one effect and accepted usage only. Separate terminal refusal and recovery passed. No provider calibration (#43, #44).

**Limits and failed development trials.** First pilot scrolled the first marker away. The first two accounting runs exposed receiver overlap beyond 17. An early review approval timed out and an extra Ctrl-C exited warm turn two. The first idle panel attempt is detailed above. Corrected fixtures preceded the corresponding reported cohorts. No missing samples in the matched stream tables. Not measured separately: exact prompt enqueue, request serialization, TLS, per-attempt retry delay, child startup, journal latency, credential contention, child peak RSS, or shutdown while the pump itself is held. No general memory bound, public provider test or physical usability claim. Revisit those questions before closing the broader tickets.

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

The old outer policy allowed both 127.0.0.1 and ::1 on the fixture port. A local two-listener probe returned success on both. The new tcp4 rule returned success and EPERM respectively. Baseline stopped before interactive setup and resumed with the hardened driver. Do not infer historical IPv4-only enforcement from earlier successes. The application route remains numeric IPv4. See [verification](development.md#guard-checks).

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
