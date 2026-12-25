# Vendored: PsychoScript (Blood)

- Source: https://github.com/anomalyco/psychoscript, folder `blood/psychoscript`
- Commit: `430022e57b26604c9ea329e3c05abd0f8b3e83ba`
- License: MIT, see `LICENSE`

Local changes:

- `package.blood` uses `source: .Blood` for `regex`, names the package `ps` to match its public namespace, and declares `.Clock` for the VM.
- `ffi/`, `host/` and `deps.sh` are not copied. The unused CLI output helper in `src/abi_support.blood` is also omitted, so `ps` does not need `.Stdio`.
- The inline string test lives in `src/builtin/string_tests.blood` so Blood does not check its live clock setup when fetching the library.
