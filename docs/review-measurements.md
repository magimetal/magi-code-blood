# Local review release measurements

Apple M5 Pro, arm64 macOS 27.0.1, Blood 0.0.22 (609f4152), release builds. Base eecddc9 and implementation caba470, same machine. No live model. Run the [development probes](development.md#file-review-verification) from each build root with the same M6 probe script.

## Guidance

Serialized synthetic request with working directory /repo and fixture rules. Additional bytes / ordinary tokens, measured by subtracting whole bodies with and without the block. Actual token delta can vary at boundaries. This does not establish provider encoding or capacity.

| Policy | Direct | Isolated eligible |
|---|---:|---:|
| Supervised | 393 / 81 | 524 / 105 |
| Readonly | 443 / 91 | 384 / 79 |
| Workspace | 397 / 81 | 528 / 105 |
| Full | 400 / 81 | 530 / 105 |

Isolated unavailable: 95 / 20. The independent mixed HTTPS capture verifies one exact insertion. Removing that insertion and normalizing the disposable path yields the previous 2,755 bytes and SHA-256. The review control compares twelve captures, including retries, at 40 turns. Closed control, open hunks and purged detail have identical request bodies.

## Context

Unchanged M5 context-probe fixture. Three processes per build, seven iterations per size, discard iteration zero per process. Median / max of 18 warm measurements, ms. Columns show base → M6. These isolate planner cost with fixed instructions; the guidance probe measures instruction cost separately.

| Turns | Component count | Draft | Plan |
|---|---|---|---|
| 2 | .356/.359 → .355/.363 | .147/.151 → .144/.148 | .410/.434 → .400/.436 |
| 40 | .848/.895 → .838/.872 | .146/.171 → .144/.152 | .857/.885 → .847/.861 |
| 200 | 2.882/3.145 → 2.844/2.917 | .148/.151 → .145/.153 | 16.609/16.773 → 16.476/16.617 |

## Review

One process per row and build. Exclude one warmup; three measured turns and one stopped turn. Ready = send to first approval, including loopback, script and any fresh worker startup. Decision = Allow to next approval or done, including the existing decision polling interval (up to 40 ms). No human wait. Eight-file case has 24 measured decisions; others three. Each row shows median/max ms. Stop = one cancellation at first decision, ms. Memory = max sampled actor RSS, KiB. Last two columns show base → M6.

| Mode, case | Base ready | M6 ready | Base decision | M6 decision | Stop | RSS |
|---|---:|---:|---:|---:|---:|---:|
| Direct tiny |5.74/5.83|6.34/6.51|44.22/44.24|44.39/44.55|.58 → .62|37856 → 39008|
| Direct typical |5.59/5.91|5.65/5.71|44.40/44.41|44.12/44.48|.68 → .57|38720 → 39072|
| Direct limit |5.50/6.17|5.91/6.07|44.19/44.28|44.45/44.70|.55 → .51|38656 → 39040|
| Direct repeat |5.93/6.21|5.90/6.23|44.62/44.64|44.35/44.39|.54 → .63|38720 → 39056|
| Direct long |5.49/5.58|5.64/5.80|44.36/44.47|44.19/44.24|.71 → .80|38656 → 38912|
| Direct binary |5.44/5.63|5.68/5.74|44.17/44.35|44.10/44.21|.59 → .56|38768 → 38960|
| Direct eight |5.48/5.67|5.84/6.11|42.98/44.75|43.13/44.79|.80 → .53|38784 → 39136|
| Isolated tiny |24.77/24.95|23.73/24.09|44.70/44.74|44.55/44.59|1.02 → .92|38832 → 38960|
| Isolated typical |23.37/24.04|23.79/27.41|44.57/44.79|44.97/45.06|1.01 → .98|38784 → 38912|
| Isolated limit |29.12/31.78|23.67/24.50|45.53/45.65|44.64/44.97|1.03 → 1.25|38704 → 38928|
| Isolated repeat |23.61/23.95|23.71/24.85|44.74/45.02|44.97/45.19|.97 → 1.18|38736 → 38928|
| Isolated long |23.55/23.71|24.17/24.82|45.15/50.25|45.00/45.13|.92 → .92|38736 → 38960|
| Isolated binary |23.69/24.16|25.39/26.51|44.33/44.56|44.44/44.75|1.20 → 1.37|38736 → 38944|
| Isolated eight |27.79/31.21|23.36/29.28|64.50/81.63|62.36/64.86|1.06 → .93|38880 → 38288|

Actor startup to initial signal: 5.54–107.68 ms base (first launch outlier), 5.37–6.73 ms M6. Typical ready median rose .06 ms Direct and .42 ms Isolated. The difference between modes includes launching a fresh confined worker and pipe traffic; not an isolated CPU measurement. Process child high water 39,813,120 → 40,075,264 bytes. RSS is not a heap allocation trace or total across simultaneous processes. Small samples do not establish tail latency or absence of leaks.

Raw patch bytes on both routes: tiny 99, typical 93, eight files 792. Full replacement of 128 KiB, 2,048 repeated rows, 64,000-byte line and binary all produced zero patch bytes, not a clipped patch. File effects were checked separately. The native private-frame case expands control characters to over 350,000 encoded bytes within the 400,000-byte limit. The retention test charges escaped rows against 1 MiB and verifies late detail stays discarded. Navigation pages stored rows; no repeated diff or filesystem work.
