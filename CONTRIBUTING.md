We do not accept pull requests from outside the maintainer team. Open an issue: a bug report or a feature request; a maintainer implements it.

## Prerequisites

- uv, for the Python package.
- Bun and Node.js 22.18 or later, for the JavaScript package.
- Rust through rustup, which installs and uses the 1.100.0 toolchain pinned in `cli/rust-toolchain.toml`, for the CLI.

## Setup

```sh
make setup
```

`make setup` installs the Python dependencies (`uv sync --locked` in
`python/`), generates the Python sync client with `make unasync`, the
JavaScript dependencies (`bun install --frozen-lockfile` in `js/`),
`cargo-deny` 0.22.3 with `cargo install --locked` when it is missing or another
version, and the git hook described below. `PKG=python`, `PKG=js` or `PKG=cli`
narrows the dependency install to one package; the hook is always installed.

## Python generated client

A fresh clone cannot import `slashinfra` until `make unasync` (or `make setup`)
runs. The Python package imports two gitignored generated directories:
`python/src/slashinfra/_sync/` is generated from the hand-written async client
in `python/src/slashinfra/_async/` with `unasync`, and
`python/src/slashinfra/_generated/` is copied from `spec/sdk.json` and
`spec/guest-programs.json`. Run `make unasync` after changing `_async/` or
those spec files, and before importing `slashinfra` or running `pytest`,
`ruff` or `ty` directly in `python/`. `make setup`, `make check`, `make test`
and `make build` run it automatically.

## Make targets

Run from the repository root:

| Target | What it runs |
| --- | --- |
| `make setup` | Install dependencies, `cargo-deny` and the prek git hook. |
| `make check` | Lint, format check and type check (and the browser bundle gate for `js/`, `cargo deny` for `cli/`). |
| `make test` | The test suites (pytest, Vitest under Node and Bun, `cargo test --locked` and the release-script pytest). |
| `make api-check` | Compare the public Python API with the last release and the JavaScript declarations with `js/api`. |
| `make api-update` | Record an intended API change, in the commit that makes it. |
| `make test-live` | Live suites against a deployment; needs `SI_API_KEY` and `SI_BASE_URL`. |
| `make build` | Wheels, ESM, CJS and declarations, and the release `si` binary. |
| `make generate` | Regenerate models from `spec/`. |
| `make help` | List the targets. |

`PKG=python`, `PKG=js` or `PKG=cli` narrows a target to one package.

## Commits

Use conventional commits scoped by package, for example `feat(js): add
snapshots` or `fix(python): parse error bodies`. Maintainer pull requests use
the pull request template.

## The pre-commit hook

`make setup` installs a prek hook (`uvx prek@0.5.12 install --hook-command
"uvx prek@0.5.12"`), pinned to the same version the `repo` workflow uses.
Hooks run on staged files only: trailing-whitespace, end-of-file and
line-ending fixes, YAML/TOML/JSON checks, merge-conflict and large-file
checks, private-key detection, `gitleaks`, `ruff check --fix` and `ruff format` for `python/` and
`examples/`, `vp fmt` and `vp lint` for `js/` and `examples/`, `cargo fmt` for
`cli/`, and `actionlint` plus `zizmor` for `.github/workflows`. Type checks and tests
stay out of the hook; CI runs them. Run everything on the whole tree with
`uvx prek@0.5.12 run --all-files`.

## Releases

Merging conventional commits is the only manual step. release-please opens
one release pull request per package; merging it bumps the version, updates
the changelog, tags `python-vX.Y.Z` or `js-vX.Y.Z` and publishes to PyPI or
npm through trusted publishing. Dependabot commits (`chore(deps)`,
`ci(deps)`) do not trigger releases.

## CI

CI runs the same `make check` and `make test` targets and never calls a real
API: there are no keys and no hosts in the workflows, and the contract tests
inject the transport.
