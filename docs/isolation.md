# ADR: macOS isolated execution preview

Decision before implementation, baseline 8aa099142605897631d54c9f9330cac496b91a7c.
Blood 0.0.22. macOS 27 arm64 local, macOS 15 arm64 CI target.

Select Apple's built-in /usr/bin/sandbox-exec for an opt-in, single-process preview.
No installation, daemon, privilege or redistribution. Apple deprecates this utility
(see local sandbox-exec(1)); policy language and imported system.sb are not stable
interfaces. No production claim. Unsupported or failed setup → refuse, never Direct.

Alternatives:

* [App Sandbox](https://developer.apple.com/documentation/security/app-sandbox)
  is maintained and entitlements-based. A signed helper with user-selected file
  grants and lifecycle integration does not fit unsigned CLI distribution today.
* [Virtualization](https://developer.apple.com/documentation/virtualization) and
  [Apple container](https://github.com/apple/container) offer a stronger VM boundary.
  Container (Apache-2.0, macOS 26+, Apple silicon) is absent locally and outside
  macOS 15 CI. Both need guest provisioning, controlled mounts, guest tools, network
  configuration, VM teardown and extra memory/startup cost. Lima (Apache-2.0) and
  Docker CLI are installed locally but no dedicated offline image or trusted VM
  is provisioned in CI. Do not mount projects in a user's existing daemon or VM.
* Linux namespaces are not a Darwin backend. No new cross-platform framework.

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

Native feasibility: default-deny without runtime support aborted Bash. Importing
system.sb and denying network, process-fork and Mach lookup allowed local creation
and reads, blocked external read/write including symlink and loopback, and refused
background sleep on macOS 27. An inherited descriptor was readable despite policy.
Blood spawn_io → spawn_child → spawn_in sets process-group and signal flags, not
Darwin POSIX_SPAWN_CLOEXEC_DEFAULT. Use pinned std.sys.ProcSys in a fresh launcher
with POSIX_SPAWN_SETEXEC and explicit stdio actions (Darwin SDK sys/spawn.h).
No shell scripts or user text in launch policy. Keep process ownership with IoChild.
