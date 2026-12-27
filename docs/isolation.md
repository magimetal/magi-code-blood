# ADR: macOS isolated execution preview

Decision before implementation, baseline 8aa099142605897631d54c9f9330cac496b91a7c.
Blood 0.0.22. macOS 27 arm64 local, macOS 15 arm64 CI target.

Select Apple's built-in /usr/bin/sandbox-exec for an opt-in, single-process preview.
No installation, daemon, privilege or redistribution. Apple deprecates this utility
(see local sandbox-exec(1)); policy language and imported system.sb are not stable
interfaces. No production claim. Unsupported or failed setup → refuse, never Direct.

## Scope

Both frontends start natively. Direct + Supervised allows ordinary project reads and asks before writes and shell commands. Direct commands run as the current user. Keep this mode for trusted projects only.

Isolated restricts individual host operations, not the app or JavaScript interpreter. Its file worker cannot launch a shell. The shell worker can write project files without requesting individual file approvals. Neither supports multi-process builds. [Optional native investigation #5](https://github.com/magimetal/magi-code-blood/issues/5) remains separate from frontend verification.

The private UI test applies an additional OS network restriction. Some macOS versions reject a second profile. Only the known installation refusal qualifies for the non-mutating recovery scenario. A valid worker offer requires successful editing. Native worker tests run separately. See [verification procedure](development.md#interactive-frontend-verification).

## Contract

One fresh process per authorized operation; no worker reuse. Files: trusted self
worker prepares metadata under OS policy and waits on a private pipe. Parent retains
policy, approvals, journal and budgets. No content access or mutation before permit.
Worker revalidates target and uses existing descriptor implementation. Shell: separate
sandboxed Bash, workspace authority independent of finer file rules. No fork, network
or host temporary directory. Use builtins or replace Bash with one system program via
exec. System runtime reads and metadata remain available. Use only dedicated trusted
workspaces without secrets, overlapping application data, untrusted mounts or hard
links to other data. Shell can change workspace files. No CPU, disk or memory quota.
Cancellation and deadlines terminate the owned process; effects can remain unknown.

For file review the same confined worker computes the comparison and retains original bytes. The parent verifies the offered path against the requested path and derives its own summary. The offer is limited to 32 KiB, phase messages to 32 bytes and the encoded review frame to 400,000 bytes including newline. General job and answer limit: 40,000,000 bytes. Inspect cannot dispatch. After Inspect only CommitReviewed may proceed. EOF, malformed or oversized previews cannot authorize writes. The parent aborts and reaps the child on exit. A lost final reply may mean Unknown. The parent never opens the review target.

Eligibility is not proof of successful launch. Unsupported, overlapping or unverified configurations cannot use host actions in Isolated. No Direct fallback. Shell denial suppresses shell suggestions. Otherwise the agent receives the single-process limits and warning that stderr is discarded. Nonzero exit alone does not prove a policy denial.

Native feasibility: default-deny without runtime support aborted Bash. Importing
system.sb and denying network, process-fork and Mach lookup allowed local creation
and reads, blocked external read/write including symlink and loopback, and refused
background sleep on macOS 27. An inherited descriptor was readable despite policy.
Blood spawn_io → spawn_child → spawn_in sets process-group and signal flags, not
Darwin POSIX_SPAWN_CLOEXEC_DEFAULT. Use pinned std.sys.ProcSys in a fresh launcher
with POSIX_SPAWN_SETEXEC and explicit stdio actions (Darwin SDK sys/spawn.h).
Only fixed startup code; shell input is a separate argument. Keep process ownership with IoChild.

## Using this preview

Install both binaries **outside** the project. Keep MAGI_CODE_BLOOD_HOME in a private
local directory separate from both. Use dedicated, canonical project directories,
not /, your home directory or a checkout containing the running executable. Verify
on your OS build before use. Other operating systems have no isolated executor.
See [commands and scopes](usage.md#execution). Direct is the default and
uses host authority. Isolated is opt-in. Full Access can skip review, never isolation.
Workspace and global choices survive restart. Session choices do not.

Use /execution status. Unavailable: check path identity, overlap and availability of
/usr/bin/sandbox-exec. Move executable and storage outside the project, then reopen.
Startup failed: check the launcher probe below. Do not assume a compatible policy
on another macOS release. A missing or invalid worker reply after dispatch means
unknown completion: inspect files before retrying. No automatic Direct retry.

## Guarantee matrix

Tests below refer to test_isolation_* in scripts/check-integrity.py or the separate
check-seatbelt.py launcher probe. Only the latter and native suite exercise OS policy.

| Boundary | Enforcement | Evidence | Limits |
|---|---|---|---|
| Files | Sandboxed preparation and content access; canonical root, ID, no-follow walk, regular single-link files, descriptor revalidation | coding, full, identity, budget | Same [replacement limits](execution-controls.md#replacement-and-recovery); not atomic, killing a write can leave partial data |
| Shell | Constant SBPL with ROOT and PROGRAM parameters; workspace writes only | probe, full, switch | Whole project writable, including hidden files, local instructions, configuration, binaries and links; not per-file permissions |
| External reads | Default deny with system.sb, program and runtime exceptions | probe and full: synthetic sibling and symlink | Metadata and sysctl reads, /bin, /usr/bin, /usr/lib, /System/Library, executable and Apple runtime exceptions remain accessible. Removing imported data access caused SIGABRT |
| Private state | Reject overlapping project, store or executable by ancestor identity. Keep model auth, settings and journal in parent | unavailable, full, linked_context | Require trusted paths, no hard links to external data, hostile renames, nested mounts or symlinked storage. Shell authority follows workspace objects. Do not put credentials in project or runtime paths |
| Environment | Empty launcher environment, close inherited descriptors except explicit stdio, PATH=/usr/bin:/bin, LC_ALL=C, HOME and TMPDIR set to project | probe, full | Shell may synthesize variables. Temp files persist. Shell stderr discarded, stdout remains user-controlled |
| Network | Deny network operations and Mach lookup | probe: controlled TCP listener receives no connection | Not a VM or side-channel defense. Trusted parent still talks to provider |
| Processes | Deny fork instead of tracking a descendant tree. Fresh process group and owned IoChild, replace launcher in place | probe: background sleep refused; stop, timeout, active_switch, close: PID gone then healthy turn | Builtins or exec one tool. No pipeline or ordinary build tree. No descendant created to reap. No guarantee on parent crash |
| Authorization | Approval, scoped epochs, meter and journal in parent; worker waits for dispatch | pending, remote, switch, outcome, faults | Timer polls authority every 200 ms plus dispatch checks; not transactional with other processes |
| Resource limits | Existing budgets, stdout tail 1 MiB, worker frames capped at 40 MB, preparation capped at 5 s; defer IoChild.abort | budget, timeout, faults, stop | No kernel CPU, memory or storage quotas. Blood abort returns no cleanup verdict. PID probes check normal teardown, not kernel failures |

The parent still loads project instructions and skill metadata, reads settings and
sends selected context. These trusted paths are outside the worker sandbox. Project
rules now use bounded nonblocking no-follow reads; linked local skill roots are
ignored. Review project text and tool output before sending it. Never use this
preview to run hostile code. Only the parent uses [OpenSSL transport](secure-transport.md). Integration and Blood dependencies remain unaudited.

## Verification

Build release apps and fixture as in [development](development.md). No login required.
Build dist/m3-before from baseline 8aa0991 in a separate checkout for comparison.

    python3 -B scripts/check-seatbelt.py
    python3 -B scripts/check-seatbelt.py dist/magi-code-blood
    python3 -B scripts/check-seatbelt.py dist/magi-code-blood-desktop
    python3 -B scripts/check-integrity.py -v -k isolation
    python3 -B scripts/measure-isolation.py dist/m3-before dist/integrity

## Release measurements

macOS 27.0.1 arm64, Apple M5 Pro, system sandbox-exec, Blood 0.0.22.
Five fresh fixture processes per cell. Median / maximum milliseconds. Loopback
turn includes provider, JS, journal and operations, excludes application setup.
Fresh Seatbelt launch with empty shell command: 19.25 / 20.03 ms. OS caches not
flushed. Repeated operations share a script, never a sandbox worker.

| Work | Baseline Direct | Direct | Isolated |
|---|---:|---:|---:|
| First read | 5.05 / 5.11 | 4.16 / 4.39 | 26.56 / 27.74 |
| 10 reads | 6.38 / 7.06 | 6.88 / 9.16 | 212.56 / 225.52 |
| 10 replacements | 10.06 / 10.71 | 12.45 / 13.92 | 219.77 / 233.61 |
| Shell printf | 7.24 / 7.80 | 10.09 / 11.29 | 31.38 / 32.32 |
| Read, edit, exec cat | 8.98 / 13.15 | 14.34 / 17.00 | 77.04 / 78.85 |
| Stop after 1 s idle in review | 0.71 / 1.02 | 1.11 / 1.34 | 1.46 / 1.93 |
| Stop running shell through PID disappearance | driver lacks barrier | 21.85 / 24.38 | 18.24 / 22.96 |

Coding turn median CPU ms: 8.52 / 13.12 / 68.06. Peak RSS MiB: 5.70 / 5.80 /
5.80. Journal bytes: 1044 / 1044 / 1063. Idle review: 1 / 1 / 2 direct children;
whole fixture CPU including startup and stop 6.85 / 9.68 / 28.55 ms. Running shell:
2 children for both new modes. wait4 reports process accounting, not simultaneous
aggregate memory. One-shot launches cost about 20 ms each here. Retain them rather
than reuse state across approvals or projects. Small samples, not throughput claims.
