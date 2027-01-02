# Execution controls: design before implementation

Current defaults: Direct + Supervised. Saved and session overrides take precedence. Single-device checks apply to Isolated workspace walks, not ordinary Direct access. Both modes retain target identity, private-state and reviewed-write freshness checks. See [current controls](usage.md#execution-controls).

Baseline 18d2f29, Blood 0.0.22. Baseline passed 81 package and 41 native tests,
check, lint, diff and all three release builds. Guard ran 77 and refused four VM fiber tests.

* Engine holds a separate linear descriptor for the active journal. Acquire a stable sidecar
  with Fs.open(ReadWriteCreateNoFollow), stat_fd and Fs.lock(ExclusiveNonBlocking)
  before first save or load. Hold through repair and failed saves. Swap only after validation.
  Never unlink locks. Use Fs.with_lock for short settings compare-and-replace transactions.
* Supervised allows local reads, asks for writes and shell, denies external and sensitive files.
  Resolve per field (built-in, user, verified workspace, session); persist only after confirmation.
  Stage answers an exact, expiring request via Engine's independent gate, not its command queue.
  Invalidate with Stop, switch, close or permission change. Do not give scripts policy state.
* Blood has std.os.openat, Fd.fstat and directory-relative metadata. Fs.resolve alone
  cannot bind the later open. Use verified descriptors and exclusive creation, refuse ambiguous
  paths. No Direct shell containment. Keep transport warnings.
* Snapshot limits per turn. Count logical model replies separately from retries. Charge reported
  input once (cached subset), output separately, script attempts before permission, mutation
  starts including failures and measured shell time. Only model steps (200 per turn) and host
  requests (100 per script) have built-in turn controls. The [other six](usage.md#budgets)
  require explicit positive overrides. Absence at one scope exposes the next scope.
  Keep metering even when no cap applies. Reaching a token cap blocks the next dispatch,
  including calls in the reply that reached the cap. Persist one result per call.
* Retain ToolStep as intent. Append a separate typed outcome by call and ordinal. No command
  text in new trace records. A missing outcome means unknown, never success. Use the same
  journal failure latch for intent and completion; recovery only saves, never executes.

## Implemented boundary

[Isolated execution](isolation.md) adds a second boundary. Permissions never expand it. Direct file mutations to app storage remain forbidden, including Full Access and Custom. Authorizing such writes could replace settings, locks, journals or authentication outside their owning services. This deliberate difference from #4 needs an owner decision. Direct shell can still bypass these rules.

In Direct and Isolated modes, Code Mode's `read` asks each time for a file named
`.env`, ignoring ASCII case. This applies even in Full Access. Denials and app
data rules still apply. Approval is one time only, even if a grant already exists.
Magi can save approved contents as a normal tool result and send them with later requests in the same session.
Names such as `.env.local` are not covered. An approved shell command can still read the file.

Execution overrides share permission epochs, including reset. Session changes invalidate temporary grants. A different window changing relevant authority invalidates pending reviews and stops running turns on the next check (200 ms timer plus synchronous dispatch checks). Other workspaces and unrelated preferences do not. Dispatch already in progress may have effects. The journal records known outcomes, including startup failure, unavailability and restrictions. A lost file-worker answer after dispatch is Unknown.

The native evidence is for local storage on macOS. The writer path accepts macOS and
Linux, but Linux has not been verified here. Other targets, missing file identity,
non-regular or multiply linked locks, and lock errors refuse ownership. Keep application
state in a private local directory on a filesystem with working advisory locks, stable
file identities, exclusive creation and atomic rename. Never remove a lock while an
instance is running. Magi does not check filesystem locality:
network, synchronized, virtual and untrusted mounts are unsupported. A successful system
call cannot detect a filesystem that ignores locks. Old versions and unrelated writers
need not cooperate. Do not run them against the same store.

The application owns a close-on-exec descriptor for `sessions/<id>.jsonl.lock`. The OS
releases ownership on process death. The next owner loads the journal under the lock,
repairs a torn tail and closes interrupted calls. No PID-based takeover or lock deletion.
The lock protects cooperative appends, not arbitrary changes to the storage root, rollback
or power loss. Killing the parent need not terminate shell descendants or undo effects.

### Reopen an interrupted session

Back up the private store with all writers stopped before changing versions.
Reopen with a compatible reader. Older readers may reject checkpoint events even
after restoring the original provider view: restoration appends another checkpoint,
not an old-format export. Keep the original intact. Do not strip unknown lines.

The app checks the committed JSONL, session ID, absolute project path and single
opening record before trimming an unterminated tail. A malformed committed line
or conflicting header blocks opening. If a save fails while running, keep the app
open and check the transcript. When the app offers `/save`, correct the storage
problem and retry. The app checks the journal and retries storage only. If the app
cannot verify the journal after a failed opening write and refuses retries, use
`/restore` and copy the prompt before `/abandon`. Pending memory does not survive
process death.

An intent alone cannot prove completion. A newline-terminated host outcome stays
recorded even when the script result is missing. Reopening adds only missing
results and the interrupted turn ending. It never repeats the action. Check the
workspace before submitting another turn. The next request includes a failed
script result with the recorded step statuses, not local recovery copies.

Process termination tests on macOS APFS stopped at the outcome newline and during
repair, compaction and restoration. Normal journal appends still use write and
checked close, with no additional sync calls. These tests do not establish
power-loss durability or protection against valid-looking forged records.

The tools package uses the pinned `std.os.Libc` grant for directory traversal via
`openat` with `o_directory()` and `o_nofollow()`. It checks directory identities and
uses `Fs.stat_fd` before reading or truncating an existing file. Creation requires
`O_EXCL`. The confirmed object, not a fresh pathname lookup, receives the write.
This is not a snapshot or a transaction against concurrent edits to that same inode.
Direct changes to application storage are denied even after a Full Access preview.
A reviewed shell command can bypass these checks. See [security](../SECURITY.md).

Settings writers compare the full typed file and generation under `Fs.with_lock`.
Every persistent save advances generation. Permission saves additionally stamp a global
or workspace epoch, even on reset. Empty workspace entries retain this stamp. The worker
checks relevant permission rules, epochs, workspace identity and isolated backend eligibility while running.
Unrelated saves no longer cancel work. Budgets remain frozen. Refresh happens before
the next turn and on destination change. A stale save fails instead of overwriting.
An Isolated backend eligibility change also clears remembered reads and rejects
the stale submission. Review the refreshed controls before resubmitting. The
final Direct check follows path validation, and the gate is read after settings
I/O. These checks do not lock out another writer after dispatch.
There is no lock across a review. The worker checks for cancellation and stale policy
at most 40 ms apart while awaiting a decision, then checks again before dispatch.
The turn monitor wakes at most 200 ms apart, sooner for completion or the
turn deadline. It probes a Pending writer without waiting on the credential
lock, even during the turn's own 401 recovery. A matching active writer
keeps the turn alive but cannot authorize a grant or effect. Review and
host checks wait in cancellable slices of at most 40 ms, bounded by the
applicable deadline. After a wait they recheck the login, workspace policy,
gate and time. An interrupted submitted refresh can require a new login.
A review waits until a decision, interruption or the earlier configured monotonic deadline
(approval or turn, turn first on ties). Both executors bound commands by the remaining
turn and shell time when configured. Approval waits do not use shell time. Settings cannot retract an action already dispatched. The timer cancels cooperative
waits, not a blocked filesystem syscall. Journal errors retain unsaved work first;
otherwise the first budget reason wins over cancellation at the terminal check.

## Local file review

The Isolated parent derives target and summary from the request. A creation has no identity markers. It must match the comparison against absent content, including empty creation. Existing files require canonical device, inode and digest markers. Same content has no patch. Complete changes require bounded unified hunks with matching counts. Metadata-only coverage has neither rows nor counts. An invalid inspection cannot authorize a write. The parent cannot verify undisclosed original bytes. The worker retains those bytes and compares them on the final descriptor.

One answer, EOF and normal worker exit are required after dispatch. A contradictory reply, trailing frame, loss or teardown timeout leaves Unknown. Only failed replacement of an existing file can report restoration. Do not replay an uncertain operation. Check the workspace and journal before issuing a new request. This does not make publication atomic or crash-safe.

First validate the target and mutation policy. For an eligible write or edit, acknowledge one host intent **before** optional content access. This records a request, not authorization. Inspection uses a verified read-only descriptor. For an existing file it requires Read or ExternalRead. With both decisions set to Ask, inspection precedes a separate mutation prompt. Denial ends that attempt. Automatic mutation never prompts just to collect history. No authorized read → metadata only, no baseline, hash or counts. Execution still uses its private rollback snapshot. A new file has no original to disclose.

An Ask inspection is always one-shot. It neither creates nor uses a session script-read grant. Denying a later mutation does not grant script access. Only a regular workspace read can be remembered. That decision lets future scripts read and return future contents at the same path until revoked or expired. External reads cannot be remembered.

No lock spans a decision. Before dispatch check the active request, cancellation, authority and deadlines again. Rewalk the parent and verify identity. Under exclusive descriptor lock, compare the entire original with any reviewed baseline and repeat the same edit transform. Commit through that handle; create exclusively for an absent file. A mismatch ends the attempt. Request a fresh proposal with a new ID; there is no automatic retry. Rollback is reported only when verified, including close status. Lost completion after dispatch → Unknown. These checks do not make replacement crash-atomic or stop non-cooperating writers.

Comparison limits per side: 131,072 bytes, 2,048 lines, 8,192 bytes per line. Result limits: 65,536 bytes, 2,048 rows and 128 hunks. Unsupported inputs or excessive output omit the patch rather than presenting a clipped diff. Execution limits remain separate. Complete patches use fixed labels and three context lines. Counts come from the same patch rows. Patches are never applied to disk.

One pending decision, one active and one latest completed turn. Each turn tracks up to 64 ordered attempts with a 1 MiB detail budget (escaped bytes plus estimated row and entry overhead, not a process memory limit). Later details or attempts that do not fit are marked. Net zero requires the same path, file identity and matching consecutive byte digests, with no observed gap. There is no aggregate across shell work, missing baselines or uncertain outcomes. This is not a Git comparison or undo log.

Revocation, departure and reload discard local detail. While idle after work, the engine checks authority at two-second intervals. On replay, only existing journal facts remain. No historical file reads. This is not secure erasure: scripts, ordinary read results, prompts and responses can already contain source in plaintext.

## Stopping a command

Stop, a destination change and orderly shutdown cancel the active turn in both
execution modes. Direct runs Bash in its own process group. The worker checks
for leader exit at roughly 50 ms intervals even with a busy pipe. After detecting
exit, it drains immediately available output and aborts the group. It checks the
1 MiB drain threshold after each complete read. On macOS with Blood 0.0.30,
the last read can exceed that threshold by up to 4,095 bytes. The retained tail still contains
at most the newest 1 MiB of raw output.
The output count covers bytes read, not bytes a stopped process might have written.
A command timeout alone returns `timed_out: true` to the script. A turn timeout
also blocks later operations.

A process that leaves the group can survive. Killing the app with SIGKILL can
leave even an ordinary child running. Check the project and running work before
retrying. Reopening repairs history, not processes, and does not replay commands.

## Sign-in changes during review

The existing turn watcher and decision loop check the original login as well as workspace authority. Ctrl-R then Ctrl-L requests logout during review. A late Once or Remember cannot authorize the next action under a replacement login. This applies inside a single script too. Cancellation is cooperative: an operation may already have started. Check the recorded outcome and inspect unknown effects before retrying. See [account recovery](usage.md#if-the-sign-in-changes).

## Verification map

Run [development checks](development.md) with synthetic fixtures only.

* `test_control_simultaneous_open`, `lease`, `mixed` and `holder_death_during_command`
  use separate native processes, pipe barriers, actual locks and independent file checks.
* `scope_effects`, `save_failure_and_conflicts`, `policy_reset_invalidates_pending`,
  `grants` and `remember_expires` cover saves, failed and successful switches, restart,
  rejection of stale decisions and grant expiry.
* `deadlines`, `short_commands`, `cumulative`, `step_limit` and `attempts_and_snapshot`
  exercise the engine against a loopback provider. Core tests use a controlled clock
  and explicit counter values for boundary arithmetic.
* `test_step` and the outcome tests inject journal errors around real effects,
  reconcile and compare two loads. App tests compare provider items, live and replayed
  rows and shared editor actions. Fault injection does not simulate power loss.

## Replacement and recovery

Blood’s `Fs.write_atomic` creates an exclusive sibling and renames it over a
pathname. `Fs.exchange` swaps two existing names. Neither checks that the destination
is still the approved inode at commit. Even a directory-relative rename would have
this problem. Neither path preserves the existing descriptor, links or all metadata.
No extra native adapter or pathname fallback is used.

Direct and Isolated keep the locked target descriptor. Before overwriting bytes,
Magi creates an exclusive 0600 sibling, writes the original (up to 16 MiB, including
binary data), syncs it and checks it by reading it back. Creation uses an empty marker.
The directory must permit creation. Magi checks the target, cancellation and deadline
again before installation. Write, truncate or sync failure triggers rollback only
if the bytes still look like this write. Verified restoration reports Failed. Uncertain
completion stops the turn. No automatic retry or recovery over a newer edit.

**After interruption:** inspect the file and hidden siblings before continuing.
On macOS, run `stat -f '%d-%i' ./source` for the affected file. Look for
`.magi-recover-DEVICE-INODE-KIND-OLDLEN-NEWLEN-TICK` in that directory.
Match the first two numbers. For `replace`, open the copy separately: it contains
raw original bytes. Check its length against OLDLEN and compare both files before
merging any work. For `create`, a file shorter than NEWLEN is incomplete. Equal
length does not establish success. A kill before staging can leave an empty new file
or an incomplete copy. Never trust a name alone: inode numbers can be reused and
copies can be stale or altered. Keep both files if unsure. Do not commit copies.

On success or verified rollback Magi removes its own checked sibling relative to
the open directory. It never sweeps old files. After a crash, uncertain write or
cleanup error, remove only the identified copy after saving your work. The file
tools reserve that prefix. Same-user programs, approved shell commands and sync
tools can still access copies. Use trusted private directories. Checks and unlink
are not indivisible. Noncooperating writers, malicious directories and power loss
are outside this guarantee. Readers can observe partial bytes. Ordinary mode,
inode and tested extended attribute survive; timestamps and special bits may change.

macOS 27.0.1 arm64, APFS: SIGKILL after four bytes left mixed bytes without recovery
on M8. The same interruption now left the original or a create marker. Native
Seatbelt worker SIGXFSZ after 8 KiB also left both kinds of records. Twelve alternating
pairs with `scripts/probe-edits.py`: median wall time for one release process including
startup, journal and 20 Direct 4 KiB edits went from 46.072 to 47.481 ms. Extra
logical data per edit: 0 → 4096 bytes during installation, none after success.
This includes one additional ordered sync per edit, not a disk allocation estimate.

An unsaved intent keeps an explicit refusal in the pending suffix. A failed outcome
append retains the known status and real operation reply, stops later dispatch and
reports append failure separately from operation status. Reconciliation compares the
durable prefix before adding missing events. If memory is lost before outcome bytes
reach disk, recovery cannot establish completion. Never repeat automatically.

The native regression suite uses a child-only file-size limit for real partial writes
and injects ENOSPC for rollback failures, not a full production disk. Close errors are tested at the
status boundary, not by forcing a physical device failure. Loopback requests after
recovery verify provider output separately from the replayed activity rows.

## M10 control checks

Run `scripts/measure-controls.py` with the M9 and candidate release executables.
The stop and revoke rows time the event through turn end, excluding two seconds
at review. CPU and RSS still cover the whole process. Medians of three on macOS
27.0.1 arm64 (ms, M9 → M10):

| Work | Small store | 256 workspaces |
|---|---:|---:|
| 100 reads | 73.66 → 65.70 | 131.88 → 131.22 |
| Stop | 0.91 → 0.87 | 0.88 → 0.83 |
| Permission change | 4.48 → 4.59 | 16.16 → 17.54 |

These samples don't establish a speedup. The worker still waits up to 40 ms
between review checks and 200 ms during other active work. In a separate
five-second watched idle check neither adapter redrew. The private native
observer holds planning, comparison or acceptance before the final authority
check. See `test_control_held_*` for reset, unrelated workspace, budget and
known-effect cases. The interactive session and expired cases use Ctrl-U and
restart. The trust, restart and other cases use Ctrl-W and a second checkout.

## Historical release measurement (macOS, Blood 0.0.22)

Run `python3 -B scripts/measure-controls.py dist/reviewed-integrity dist/integrity`
with local release binaries. The baseline is PR #23 at 3145ac2, not main: main lacks
this controller and per-operation events. Each column gives median of three isolated
runs. Wall time covers Send through turn end with a loopback provider. CPU (user plus
system) and peak resident memory come from wait4 for the fixture process, including
startup and teardown. They are not per-operation allocation counts.

| Workload | Wall ms before → after | CPU ms before → after | Peak MiB after | Journal bytes |
|---|---:|---:|---:|---:|
| 100 tiny reads | 34.78 → 34.52 | 36.85 → 37.19 | 5.70 | 16,694 |
| 500 sequential reads | 145.08 → 142.22 | 147.24 → 146.08 | 5.81 | 81,894 |
| 100 replacements | 40.80 → 69.12 | 42.83 → 47.28 | 5.69 | 17,700 |
| 100 reads, 256 populated workspace overrides | 91.49 → 92.70 | 93.04 → 94.82 | 6.67 | 16,694 |
| 2 seconds awaiting approval | 2008.73 → 2010.28 | 10.99 → 11.30 | 5.34 | 563 |

Each completed operation wrote one intent and one outcome. The OS reported zero block
counters even for writes, so those counters cannot quantify physical I/O. Allocation
counts were not available from these uninstrumented binaries. This is a small local
sample, not a throughput guarantee. The added snapshot, lock and ordered flush cost
about 0.28 ms per tiny replacement here. Larger stores increase validation cost:
consider optimizing duplicate-key checks separately, not caching stale authority.
