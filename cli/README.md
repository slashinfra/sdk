# si

`si` is the SlashInfra command-line client: it creates SVMs (cloud VMs that sleep when idle), runs programs and background jobs in
them, copies files, opens ports, mints grants and runs coding agents.

## Install

```sh
curl -fsSL https://slashinfra.com/install | sh
```

The installer downloads `si` from [GitHub Releases](https://github.com/slashinfra/sdk/releases), puts it at `$HOME/.local/bin/si`, adds that directory to `PATH` and turns on shell completion.
It runs on macOS and Linux, on x86-64 and ARM64. The Linux binary is static, so it needs no glibc or other shared library.

Until 1.0.0 a minor release may contain breaking changes: see [the beta note](../README.md) and run `si update --check` before you update.

## Make targets

From the repository root: `make setup PKG=cli` (installs `cargo-deny` 0.22.3 when it is missing), `make check PKG=cli` (fmt, clippy with the pedantic group and `-D warnings`, `cargo deny check`),
`make test PKG=cli` (`cargo test --locked` and the release-script pytest), `make build PKG=cli` (`cargo build --release --locked`).
The crate pins Rust 1.100.0 in `rust-toolchain.toml`.

`scripts/build.py` builds the four release targets, writes the manifest and checksums, and extracts the changelog.
The release workflow publishes the complete `cli-vX.Y.Z` release as Latest, then verifies the installer and `si update`.

## Tests

`cargo test` builds the binary and drives it against local fixture servers; it never calls a real API. A debug build reads the
`SI_TEST_*` variables of `src/environment.rs` to reach those servers: `SI_TEST_SVM_ORIGIN` (the `test_origin()` hook that points the
SVM API at a local server), `SI_TEST_SVM_IDENTITY_PATH` (the workload identity program), `SI_TEST_DOWNLOAD_ORIGIN`,
`SI_TEST_LOGIN_POLL_MS`, `SI_TEST_LOGIN_WINDOW_MS`, `SI_TEST_RECONNECT_GIVE_UP_S`, `SI_TEST_LIVENESS_S` and `SI_TEST_PRESENCE_S`. A
release build ignores all of them.

Set `SI_TIMING=1` to write one JSON line per phase (`config`, `resolve`, `discovery`, `token`, `request`, `connect`, `websocket`,
`exit`) to standard error with its host, start offset and duration in milliseconds; leave it unset for normal output. Set `SI_DIAG=<value>`
to send the `x-si-diag: <value>` header on requests to the API, auth and machine hosts. Neither logs credentials.

The tests read the guest names from `src/guest.rs`, so a clone of this repository is enough.

## Docs

Usage, command reference and examples: https://slashinfra.com/docs/start/cli
