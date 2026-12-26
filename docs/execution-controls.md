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
