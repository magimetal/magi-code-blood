# Secure transport decision

Baseline d4c8f8c895c5ceea559c8f1fc4a0a4f18356223b, Blood 0.0.22. Experimental.
No live account used. No independent audit of this integration.

## Decision and compiled feasibility

Keep [Blood HTTP](https://github.com/anomalyco/blood/tree/v0.0.30/pkg/http).
Blood replaced its Linux-only TLS OpenSSL package with
[tls.awslc](https://github.com/anomalyco/blood/tree/v0.0.30/pkg/tls/awslc) in
0.0.28. Magi still uses blood-codex's separate Homebrew OpenSSL adapter.
`codex.Verified` implements the streaming `http.Tls` service, not the `tls.Tls`
service used by the reactor. Neither AWS-LC layer handles our requests or PKCE.
Do not provide an unaudited layer as a fallback.

For HTTPS, `connect_verified` resolves the host, dials a checked IPv4 address
and completes the verified TLS handshake. `HttpStream.open_tls_with_cancel` takes
the stream for HTTP. Only the plain HTTP loopback fixture uses
`HttpStream.open_with_cancel`. IPv6-only hosts remain unsupported.

TlsIssuer.next, TlsStream.mint/parts/unpack and
an issuer-local pool permit an alternative provider. Startup consumes an owned
`std.os.Fd`. On failure it returns the descriptor in `TlsConnectError` and the
caller closes it. On success the stream takes ownership. Handshake, write and read use
50 ms or shorter cancellation slices. No ALPN offer: HTTP/1.1. The unrelated
synchronous connect interface refuses rather than falling back. defer closes
on error or early completion. Layer teardown drains unclosed slots.

Probe: release integrity.main + scripts/check-https.py. Trusted stream and Stop
passed. Initial unknown issuer: zero HTTP requests but four handshakes. Corrected
classification: one handshake, terminal trust error. Original hard linking against
Homebrew OpenSSL prevented sandboxed worker startup. Replaced it with fixed-path
late binding, not a wider sandbox. Isolated coding and all 90 original native tests
passed. Local macOS 27.0.1 arm64, OpenSSL 4.1.1. No network client subprocess.

Alternatives:

- [URLSession](https://developer.apple.com/documentation/foundation/urlsession)
  offers Apple trust and OS updates. Would own dialing, need delegate lifetimes,
  redirect and credential policy, ephemeral caches and a bounded bridge to Blood.
- [libcurl multi](https://curl.se/libcurl/c/libcurl-multi.html) offers cancellable
  transfers on many platforms, curl license. Local Apple curl 8.7.1 supports multiple
  TLS backends. Adopting it would also replace dialing, HTTP parsing, address checks,
  retry and callback ownership. Neither fits the connected socket interface.
- [OpenSSL](https://docs.openssl.org/3.5/man3/SSL_set1_host/) is maintained under
  Apache-2.0. Homebrew supplies security updates. It accepts nonblocking sockets,
  verifies server identity and provides PKCE SHA-256. Build and update instructions
  below. No independent assurance beyond vendor maintenance and listed tests.

## Setup and supported paths

On Apple silicon macOS use Blood 0.0.30, Apple Clang 17+ and a patched
OpenSSL 3 or 4. Run `brew install openssl`. From the repository root, export
`BLOOD_CC="$PWD/scripts/openssl-cc"` before running Blood. Blood removes CPATH
from native compiler jobs. This compiler wrapper calls Apple Clang and supplies
the include directory and absolute libssl.dylib path only for secure.c.
It uses `brew --prefix openssl`, or an explicit absolute `OPENSSL_PREFIX`
for a trusted installation outside projects. Do not use paths from project files.
The application neither consults those variables nor runs Homebrew. No library
is bundled. Homebrew users run `brew upgrade openssl` for security fixes;
other installations need equivalent updates from their maintainer.
For standalone consumers use the installed Homebrew SDK. Blood 0.0.22 rejected
headers under a temporary prefix for an external Git dependency. This is a
compiler restriction, not a TLS readiness failure.

- Without the compiler setting or headers the adapter compiles a local-only stub.
  With explicit configuration the wrapper rejects an incomplete installation.
- Missing libraries, missing symbols or a different major version disable sign-in.
  Restore matching libraries or rebuild in a fresh checkout after changing prefixes
  or upgrading major versions. Repeat the offline HTTPS checks.
- If system roots cannot load, repair macOS /etc/ssl/cert.pem. Never disable
  verification or install test CAs. History, drafts and settings remain local.

| Consumer | Composition | Evidence / limit |
|---|---|---|
| Terminal and desktop | main provides Secure and Browser. Engine.serve_live keeps only the token path, resets Client and installs Verified(SYSTEM_CA). | macOS arm64 release smoke; missing roots show a shared notice, drafts remain usable. No real sign-in. |
| Native integrity | Same Verified layer; one temporary CA, localhost mapped to 127.0.0.1. Separate plaintext M3 fixture permits literal loopback only. | Offline trust and HTTP tests, not evidence for public DNS or provider availability. |
| Standalone codex | [README](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md) installs the root services. Caller owns composition, trusted paths and cancel source. | Separate project lock, check and release run load system trust without credentials. No browser dependency. |
| Other platforms / prefixes | No live support claim. No backend chooser. | Unsupported builds not tested. Local features do not require successful TLS setup. |

## Credential routes

Before M4 the live engine selected Blood TLS and DNS. The token, model and
Responses routes used Blood HTTP. PKCE used std.crypto.sha256. The browser
launcher passed its URL in process arguments. HTTP remains first-party; there
is no experimental TLS retry. Callers are in [blood-codex](https://github.com/magimetal/blood-codex/blob/f3afbecbcad0487d8f0780136ec7465242016ea8/README.md) unless noted.

| Caller / previous boundary | Destination and private data now | Deadline, retry and proof (scripts/check-https.py) |
|---|---|---|
| app.sign_in -> start_login, OS launcher | Browser to https://auth.openai.com/oauth/authorize via macOS Launch Services. Public client ID, random state and S256 challenge; no verifier. Browser owns navigation, cookies and trust. | URL intentionally visible and copyable. No shell, no app-supplied argv. Manual open if launch fails. Synthetic flow only. |
| finish_login or finish_pasted, formerly reusable challenge | GET /auth/callback at 127.0.0.1:1455. Registered redirect uses localhost. Code and matching state required. Pasted address only via package API. | 180 s listener, 2 s per head within that limit, 16 KiB; Stop closes it. Linear challenge consumed once. test_login, test_cancel_listener. |
| redeem -> post_form | POST https://auth.openai.com/oauth/token with code, verifier, client ID and redirect. No bearer. | Standard budget below; no automatic replay. test_login, test_store_failure, test_ambiguous_exchange. |
| locked_tokens -> post_form | Same endpoint with refresh token and client ID. Expiry within 60 s or rejected access triggers a locked re-read and a private recovery marker before POST. | Standard budget plus cancellable lock acquisition up to 60 s. No automatic replay of an uncertain generation. test_concurrent_rotation, test_recovery_restart, test_recovery_waiter. |
| app.ask_offers -> models | GET https://chatgpt.com/backend-api/codex/models?client_version=0.177.3 with bearer and account ID. | Standard budget, one 401 recovery. test_models, test_stop_models, test_model_limits. |
| app.Codex -> respond | POST https://chatgpt.com/backend-api/codex/responses with bearer, account, thread, model, instructions, history and tool results. | Streaming budget and application retries below. test_delta, test_mixed_retries, test_replay, test_privacy. |

The live Codex method, path, host, version and client ID are fixed. Reject all service
3xx responses before following Location. No proxy discovery, environment proxy,
cookie jar, persistent response cache, ambient HTTP authentication or automatic
request replay. Project files, settings, skills and model output cannot choose
Codex trust or endpoints. The separate OpenAI-compatible route uses a user-set
API base and exact model. Remote bases require a DNS name, global IPv4 answers
and a certificate verified against the system roots for that name. The only
plaintext destination is literal 127.0.0.1, without a key. An optional key is
resolved by name and attached only after verified HTTPS connects. Neither route
uses project files or model output to select a destination. Direct shell execution is still privileged: a hostile host
or Direct command can modify local dependencies or state. Isolation is separate.

## Trust and ownership

- OpenSSL client, TLS 1.2 minimum, default chain and time checks against macOS
  /etc/ssl/cert.pem, not personal Keychain anchors or Apple trust evaluation.
  No additional revocation or pinning guarantee. SNI and DNS SAN checks use the
  URL name, never the dialed IP. No CN fallback, partial wildcard or trust callback.
  No OpenSSL configuration file loading by this adapter. Trust the OS, clock,
  Homebrew and parent launch environment; not designed for hostile loader injection.
- DNS-SD asks for IPv4 only. Keep up to eight answers from the first batch,
  reject malformed or non-global addresses using Blood HTTP policy before
  dialing, and try distinct addresses in order. An IPv6-only host is unsupported;
  a dual-stack host uses its IPv4 addresses. Local fixtures use 127.0.0.1 only.
- Each TCP attempt gets a share of the remaining connection time. A failed dial
  can advance to the next address. Once TCP connects, verify TLS against the
  original name and hand the stream to HttpStream.open_tls_with_cancel. Neither
  a TLS failure nor a submitted request triggers address fallback.
- The root must provide the extern service (a private local provider was refused
  by the compiler). Keep the Handle field private. The C ABI uses 64-bit handle
  values, checked descriptor narrowing, 32-bit results, byte slices with size_t
  lengths. No retained Blood buffers. pthread_once resolves typed function pointers.
  DNS callbacks run inside ProcessResult with native context only. No background
  transfer or callbacks after scope exit. Linear HTTPS streams have one HTTP owner;
  never share one stream for concurrent calls. The pool mutex protects slots, not
  I/O. A successful start transfers close responsibility; no connection reuse.
- codex grants codex_ssl_* only. HTTP declares Clock, Fs, Net, Process, Random and
  Scheduler; codex starts no child. Consumers grant allow_ffi. The app additionally
  links CoreFoundation/CoreServices for magi_open_authorization. The app declares
  HTTP directly and retains its source-qualified `.Blood` grants through HTTP:
  Clock for schedule, Fs for tls, and Fs and Net for tls.io. No wider worker
  filesystem or network grants. See [isolation](isolation.md).
- PKCE uses OS entropy via std.sys.Random and OpenSSL SHA-256 (RFC 7636 test vector).
  Base64url, JSON, encoding, IP checks, HTTP, SSE, runtime, FFI, storage and this
  integration remain unaudited. Token claims identify the account, not independent
  signature verification. No memory-erasure guarantee. Browser history and clipboard
  are outside app logging policy. See [RFC 8252](https://www.rfc-editor.org/rfc/rfc8252),
  [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700) and
  [RFC 9525](https://www.rfc-editor.org/rfc/rfc9525). Fixed localhost redirect for
  provider compatibility, not a random port. A busy port prevents listener login.

## Limits and guarantees

Monotonic elapsed time; wall time for expiry. DNS consumes the 10 s connect
budget including TCP and TLS. Standard requests: 30 s upload/headers, 30 s
idle, 60 s total. Responses: 120 s upload/headers, 300 s idle, total_ms=0
means no transport total (stream_opt_deadline returns None). App turn timer
cancels outstanding work including lock waits and backoff. Package users must
supply their own overall cancellation. Stop and shutdown cancel the active source;
switching cancels a running turn too. DNS and nonblocking TCP setup poll in
40 ms slices. A dial owns its socket until TLS accepts it. The poller unregisters
before socket teardown, including on connect_finish failure. A shorter caller
limit caps the shared connection budget. There is no hard bound on resolver IPC,
trust file I/O or browser launch.

The private setup-barrier tests use a loopback-only Seatbelt profile and an
interposer. They hold a DNS-SD reply or withhold writable notification after
a real EINPROGRESS. The latter tests a pending completion, not a lost packet.
The listener checks EOF before any TLS bytes. The next prompt encounters a
refused first address, then completes one verified request to the fixture.

Wire head 65,536 bytes including trailing CRLF. Body 16 MiB including SSE,
refusal text 64 KiB, TLS read/write 16 KiB, SSE line 1 MiB and event data 4 MiB.
An oversized refusal keeps its HTTP status. Codex stops reading at the refusal
text cap and can classify a complete quota or rate code within that prefix.
Provider text is not shown. No content decompressor. Pull reads stop while Blood handles events. These caps
are not a heap bound: JSON, transcript, task channels and application signals can
allocate additional memory. test_header_limits, test_refusal_limits,
test_model_limits and test_sse_limits check below, at and above each boundary.

Only respond owns transient replay: four attempts with cancellable 1/2/4 s
backoff and one separately guarded 401 recovery. Mixed test: five Responses
requests plus one refresh. Structured 429 quota is terminal; rate limits and
5xx use that loop. Inside a successful HTTP stream, explicit server errors,
overload, rate limits, slow-down codes and an interrupted response share that
same budget. Retry the identical provider request with any earlier accepted tool
results. Each attempt owns a fresh answer. No synthetic user message is added.

An unfinished function item cannot authorize execution. Read the terminal
event for the reason. A subsequent completion or EOF still rejects that batch.
Output limits, filtering, malformed replies, conflicting completion, quota,
unknown failures and context exhaustion do not trigger automatic replay.
Only fixed failure categories reach the user or journal. Invalid headers,
trust, policy, timeout and backend setup errors remain terminal. Ordinary
transport EOF can retry. It never establishes success.
`.Restart` discards partial display. Persisted intent still precedes `code_mode`.
The fixture verifies one accepted effect after a replaced partial call, usage,
two reloads and subsequent model input. No general exactly-once guarantee.

## Credential continuity and recovery

One Responses or discovery call pins the account and login at first selection,
before waiting for refresh. Every explicit login creates a new random local
login stamp, even for the same account. Legacy files default to an empty stamp.
Rotation retains the stamp. A caller checks both values before using a fast
replacement, after acquiring the lock and on every retry, including after
backoff. The client checks again on the prepared connection and before returning
an answer. The lock doesn't cover the response stream. A later change can't
retract an in-flight request or change its headers. The apps require a separate
choice before sharing saved history with a new or unproven login. That choice
lives in memory, never in the session journal.

Login holds the private store lock through exchange or discard. Sign-out
removes the store, including a recovery marker, or reports contention.
Cooperating processes use the same path and lock. Use a private local directory
and upgrade all clients together. Old writers, hostile processes, restored
backups and storage that ignores locks or flushes are outside this guarantee.

1. Ready: under the lock, re-read the file. Reuse a usable replacement for
   the original login. Otherwise build the form and validate the destination.
   Resolve, connect and verify TLS while Ready is still on disk. Keep that stream.
   A failure here leaves the previous record available for a later attempt.
2. Check cancellation, then replace the file with Pending (account and login
   stamp only). This precedes the first call that can submit the form:
   `open_tls_with_cancel`, or `open_with_cancel` for the private HTTP fixture,
   which combines connection setup and sending.
   No access or refresh credential remains in this record. If publication or
   sync fails, do not POST. Readers who see pending wait for the lock and
   re-read. If still pending, require explicit login. The instantaneous status
   reports no usable sign-in during this interval.
3. Send once. Only a complete, successful reply with the original account can
   replace pending with ready. An omitted refresh field authorizes retaining
   the old value; a present null, empty or non-string value does not. A rotated
   generation or a confirmed continuation can later refresh normally.
4. An interrupted, refused, malformed or foreign reply, or failure to publish
   the replacement, leaves pending. No rollback or delayed cleanup writes.
   A crash after publishing pending but before sending also requires login.
   A redirect, cancellation, timeout or EOF after the boundary cannot prove
   non-delivery. Do not retry the old credential. Successful explicit login
   replaces pending. Even a delayed same-account 401 cannot use that login.

Each publication uses an exclusive sibling (0600 less umask), stable file
sync, close, atomic rename and parent directory sync. Rename commits visibility.
A directory-sync error after rename reports a storage failure but cannot undo
publication: the new complete record may already be visible. In particular,
the marker must pass both syncs before any POST. Process death can strand a
private staging file, never read for recovery. No secret journal, secure erase,
power-loss test or guarantee against filesystem rollback. Sign-out is a locked
unlink followed by a directory sync, not a guarantee of durable erasure.
The writer removes its own unpublished file on a handled failure. A name alone
doesn't prove ownership after a crash. Leftover siblings are inert and can
contain secrets. Keep the directory private.

New locks start at 0600. The previous release could leave an empty 0644
lock under umask 022. The first writer opens it without following symlinks,
checks for a regular empty file with exactly one link and rechecks after
acquiring the exclusive lock. If still 0644, the writer narrows it to 0600
and verifies the result on the same descriptor. It never replaces the lock.
Blood's Stat has no owner UID. This assumes a trusted local store and relies
on the OS to enforce descriptor permission changes. For an unsupported mode,
linked or nonempty file, or failed migration, stop all clients and check
ownership and permissions. Don't delete a live lock.

Logout captures the login the app displayed before cancelling work. Under the
writer lock, removal requires the same account and login stamp, including for
an abandoned Pending record. A normal renewal still matches. A fresh explicit
login does not. Legacy records with empty stamps cannot distinguish two
unstamped logins to the same account.

| Last confirmed step | What to do |
| --- | --- |
| Setup failed or Pending failed before rename | Fix the connection or storage problem and try again. |
| Writer active | Wait for the winner. Stop cancels a wait. Busy logout did not remove the login. |
| Pending and no writer | Use `/login`. Don't restore an old file. |
| Ready replaced | Use the new credentials. The login stamp stays the same on refresh. |
| Directory sync failed | Check visible state and repair storage. A visible change may not survive power loss. |
| Removal succeeded | Signed out. Sign in deliberately for more provider work. |

No provider error body in Failure.text. Trust errors suggest clock, hostname or network checks;
missing transport suggests checking OpenSSL and roots. Settings and local sessions
remain available. Normal prompts, model text and tool data are not sanitized.

## Reproduce offline

Follow [development](development.md). `./dev packages verify` runs the native
OpenSSL probes from the exact Codex commit locked by the app. The app build
still uses its own [compiler wrapper](../scripts/openssl-cc). Run python3 -B scripts/check-https.py -v
on the release integrity executable. Python ssl serves disposable certificates
issued with Homebrew openssl; leave loopback 1455 free. No user trust changes,
accounts or debug logs. Missing backend, fixture or empty selection fails the lane.
MemFs tests cover legacy decoding, typed transitions and failed staging at both
writes. Native test_account_* and test_recovery_* cases use independent processes,
loopback barriers and bounded lock-descriptor observation with macOS lsof.
Run as an ordinary user: two cases deny directory writes before or after POST.
They check header pairs and count generations in memory; no private payloads
belong in logs. A killed process tests restart, not sudden power loss.

On macOS 27.0.1 arm64 with OpenSSL 4.1.1: 49 HTTPS and 90 original native cases
passed. One run measured 12.0 ms to first delta before final release and 50.7 ms
from Stop to observed disconnect. Twelve turns on one engine left zero active
server handlers. These are local observations, not service targets or proof of
zero native allocations. CI versions and exact runs belong in the PR.
