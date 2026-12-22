# SlashInfra SDK

Official Python and TypeScript clients for the [SlashInfra](https://slashinfra.com) API, and `si`, its command-line client; usage documentation and the API reference live at [slashinfra.com/docs](https://slashinfra.com/docs).

[SlashInfra](https://slashinfra.com) is a cloud for agents: it runs agents, apps and databases on Serverless Virtual Machines (SVMs), full VMs with their own URL, inbox and desktop that come set up with common runtimes, browser tools and coding agents. An SVM sleeps when idle and wakes on the next request at the same address, runs scheduled commands, and can be snapshotted and forked. You drive it from the browser, from the `si` command line, or from your own code with these clients.

Until 1.0.0 the CLI and SDKs are in beta: a minor release (0.x → 0.y) may contain breaking changes, listed first in its notes. Read the release notes before you update: `si update --check` prints them.

## Quickstart

```sh
pip install slashinfra
```

```python
from slashinfra import Slashinfra

si = Slashinfra()
vm = si.svms.get_or_create(name="user-ada")
vm.files.write("/home/user/app.py", "print('hi')")
print(vm.exec(["python3", "app.py"], cwd="/home/user").stdout)
```

```sh
npm install slashinfra
```

```ts
import { Slashinfra } from 'slashinfra'

const si = new Slashinfra()
const vm = await si.svms.getOrCreate({ name: 'user-ada' })
await vm.files.write('/home/user/app.py', "print('hi')")
console.log((await vm.exec(['python3', 'app.py'], { cwd: '/home/user' })).stdout)
```

## Packages

| Package | Folder | Registry |
| --- | --- | --- |
| `slashinfra` (Python) | [`python/`](python/) | [pypi.org/project/slashinfra](https://pypi.org/project/slashinfra/) |
| `slashinfra` (JavaScript: Node.js, Bun and browsers) | [`js/`](js/) | [npmjs.com/package/slashinfra](https://www.npmjs.com/package/slashinfra) |
| `si` (command-line client) | [`cli/`](cli/) | [slashinfra.com/install](https://slashinfra.com/install) |

Both clients' models are generated from the OpenAPI documents in [`spec/`](spec/): `api.openapi.json` for the API and `svm.openapi.yaml` for the SVM API. Generated models are committed, so a spec change is one reviewable diff.

## Examples

Eight runnable use cases in both languages, from a browser terminal to a software factory and an eval harness: [`examples/`](examples/).

## Setup

```sh
make setup
```

This installs the Python dependencies (`uv sync --locked` in `python/`), generates the ignored Python sync client with `make unasync`, the JavaScript dependencies (`bun install --frozen-lockfile` in `js/`), `cargo-deny` 0.22.3 when it is missing or another version (the crate pins its Rust toolchain in `cli/rust-toolchain.toml`), both example projects (`examples/`) and the prek git hook. The Python package cannot be imported from a fresh clone until `make unasync` (or `make setup`) runs. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Make targets

Run from the repository root. `PKG=python`, `PKG=js`, `PKG=cli` or `PKG=examples` narrows a target to one package; the default runs all four.

| Target | What it runs |
| --- | --- |
| `make setup` | Install dependencies, `cargo-deny`, the example projects and the prek git hook. |
| `make check` | Python: ruff lint, ruff format check, ty. JavaScript: Vite+ (`vp lint`, `vp fmt --check`, `vp check` type check), browser bundle gate. CLI: `cargo fmt --check`, `cargo clippy -D warnings` and `cargo deny check`. Examples: ruff, ruff format, ty, `vp lint`, `vp fmt --check`, `vp check` type check. |
| `make test` | pytest; `vp test` (Vitest) under Node and the same suite under Bun; `cargo test --locked` and the release-script pytest for `si`. |
| `make test-live` | Live suites against a deployment: pytest `tests/live`; `vp test test/live/sdk.test.ts`; the browser suite `vp test --config vite.live.config.ts` (Chromium via Playwright). Requires `SI_API_KEY` and `SI_BASE_URL`, and refuses the production API. |
| `make build` | `uv build`; `vp pack` ESM, CJS and declarations; `cargo build --release --locked` for `si`. |
| `make generate` | datamodel-code-generator into `python/src/slashinfra/_models.py` and `_fields.py` (TypedDict bodies); openapi-typescript into `js/src/generated/api.ts`. |
| `make skill` | Regenerate the Commands section of `skills/si/SKILL.md` from the CLI command tree. |
| `make help` | List the targets. |

CI runs the same targets for Python 3.11 to 3.14, Node.js 22, 24 and 26 and Bun. It never calls a real API: contract tests inject the transport.

## Release flow

1. Merge conventional commits scoped by package, for example `feat(js): add snapshots` or `fix(python): parse error bodies`.
2. [release-please](https://github.com/googleapis/release-please) opens one release PR per package. Merging it pushes to `main`, where release-please creates the `python-vX.Y.Z`, `js-vX.Y.Z` or `cli-vX.Y.Z` tag and drafts the GitHub release. Only the CLI becomes Latest, after all its downloads are available on [GitHub Releases](https://github.com/slashinfra/sdk/releases).
3. The same [`release.yml`](.github/workflows/release.yml) run then publishes the release: the Python job builds with `uv build` and uploads to PyPI; the JavaScript job builds and runs `npm publish --provenance`. Both use trusted publishing through the `pypi` and `npm` GitHub environments. No registry tokens are stored.

## Security

Report vulnerabilities to security@slashinfra.com. See [SECURITY.md](SECURITY.md).

## Contributing

Contributing: issues only, see CONTRIBUTING.md.

## License

[Apache-2.0](LICENSE).
