# Secure transport decision

Baseline d4c8f8c895c5ceea559c8f1fc4a0a4f18356223b, Blood 0.0.22. Experimental.
No live account used. No independent audit of this integration.

## Decision and compiled feasibility

Keep [Blood HTTP](https://github.com/anomalyco/blood/tree/v0.0.22/pkg/http).
The compiled codex.Verified layer implements http.Tls directly. No second request
stack. HttpStream.open_with_cancel dials a checked IP then calls connect_start(u64,
TlsConnectConfig) -> TlsStream. TlsIssuer.next, TlsStream.mint/parts/unpack and
an issuer-local pool permit an alternative provider. The caller retains the FD
on failed startup. Otherwise the stream owns it. Handshake, write and read use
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
