# Execution controls: design before implementation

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
  paths. No shell containment. Keep transport warnings.
* Snapshot limits per turn. Count logical model replies separately from retries. Charge reported
  input once (cached subset), output separately, script attempts before permission, mutation
  starts including failures and measured shell time. Use monotonic deadline and cancellation.
* Retain ToolStep as intent. Append a separate typed outcome by call and ordinal. No command
  text in new trace records. A missing outcome means unknown, never success. Use the same
  journal failure latch for intent and completion; recovery only saves, never executes.

## Implemented boundary

The native evidence is for local storage on macOS. The writer path accepts macOS and
Linux, but Linux has not been verified here. Other targets, missing file identity,
non-regular or multiply linked locks, and lock errors refuse ownership. Keep application
state in a private local directory on a filesystem with working advisory locks, stable
file identities, exclusive creation and atomic rename. Never remove a lock while an
instance is running. Blood 0.0.22 exposes no portable filesystem locality check here:
network, synchronized, virtual and untrusted mounts are unsupported. A successful system
call cannot detect a filesystem that ignores locks. Old versions and unrelated writers
need not cooperate. Do not run them against the same store.

The application owns a close-on-exec descriptor for `sessions/<id>.jsonl.lock`. The OS
releases ownership on process death. The next owner loads the journal under the lock,
repairs a torn tail and closes interrupted calls. No PID-based takeover or lock deletion.
The lock protects cooperative appends, not arbitrary changes to the storage root, rollback
or power loss. Killing the parent need not terminate shell descendants or undo effects.

The tools package uses the pinned `std.os.Libc` grant for directory traversal via
`openat` with `o_directory()` and `o_nofollow()`. It checks directory identities and
uses `Fs.stat_fd` before reading or truncating an existing file. Creation requires
`O_EXCL`. The confirmed object, not a fresh pathname lookup, receives the write.
This is not a snapshot or a transaction against concurrent edits to that same inode.
Direct changes to application storage are denied even after a Full Access preview.
A reviewed shell command can bypass these checks. See [security](../SECURITY.md).

Settings writers compare the acknowledged typed file, including its generation, under
`Fs.with_lock` before atomic replacement. Every persistent save advances the generation,
even a reset to old values. A conflict retains the old view and requires reopening.
There is no lock across a review. The worker checks for cancellation and stale policy
at most 40 ms apart while awaiting a decision, then checks again before dispatch.
Settings cannot retract an action already dispatched. The timer cancels cooperative
waits, not a blocked filesystem syscall. Journal errors retain unsaved work first;
otherwise the first budget reason wins over cancellation at the terminal check.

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
