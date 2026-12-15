# Agent guide

This repository is the public SlashInfra SDK: the Python and TypeScript clients, built from the OpenAPI documents in `spec/` and released independently, and the `si` command-line client.

## Rules

- This is a public project run as one: `@slashinfra/maintainers` owns everything (`CODEOWNERS`), issue forms are the way in for outside users, and pull requests are for maintainers only (see `CONTRIBUTING.md`).
- Inside this repository, prefer structure over brevity: split modules by responsibility, inject dependencies (transport, clock, config) instead of reaching for globals, and keep one stable public facade over the private modules. No speculative abstraction: no plugin system, no middleware chain.
- Keep dependencies minimal and established. Pin exact tool versions from each project's own release feed (GitHub releases or changelog), not only from the registry. No dependency newer than 14 days enters through uv (`exclude-newer` in `python/pyproject.toml`) or Bun (`minimumReleaseAge` in `js/bunfig.toml`). Dependabot opens security updates only (`.github/dependabot.yml`); a security fix does not wait the 14 days.
- No custom shell or Python scripts. Makefile targets call tools directly; a one-line shell command is fine. `cli/scripts/` is the documented exception: the release build and publish, with their verification.
- Public, user-facing functions, classes and types need TSDoc or docstrings with an `@example` / `Example:` block. Internal code gets no comments.
- TypeScript is strict and never uses `any`. Python is fully typed and stays clean under `ty`.
- Usage documentation lives on the [docs site](https://slashinfra.com/docs). Package READMEs stay short and maintainer-facing: purpose, a five-line quickstart, and the package's make targets. The root, `js/` and `python/` READMEs also keep one paragraph about SlashInfra under the purpose line, because registries and code-search sites index them; keep it factual and in step with the website.
- CI never calls a real API. There are no keys and no hosts in the workflows; contract tests inject the transport.
- Use conventional commits scoped by package: `feat(js): …`, `fix(python): …`.
- Pin every GitHub Action by full commit SHA with a `# vX.Y.Z` comment.
- Pin every pre-commit hook repository by full commit SHA with a `# vX.Y.Z` comment in `.pre-commit-config.yaml`; `make setup` installs the pinned prek (`uvx prek@0.5.12`) and its git hook, and hooks run on staged files only.
- Never edit a generated file by hand. Change `spec/` and run `make generate`.

## Layout

```
spec/                     OpenAPI documents, copied from the docs site
python/                   PyPI package `slashinfra` (uv, uv_build, pydantic)
  src/slashinfra/         public client and committed generated models
  tests/                  contract tests
js/                       npm package `slashinfra` (Bun, Vite+)
  src/                    public entries; committed generated types
  test/                   contract tests
cli/                      Rust crate `slashinfra-cli`, bin `si`; scripts/ builds and publishes releases
.github/                  CODEOWNERS, dependabot.yml, ISSUE_TEMPLATE/, pull_request_template.md
.github/workflows/        repo.yml, python.yml, js.yml, cli.yml and release.yml
.pre-commit-config.yaml   prek hooks, pinned by SHA
release-please-config.json, .release-please-manifest.json
```

`js/src/browser.ts` is the browser entry and must stay free of Node built-ins. Its gzip size is capped at 15360 bytes by `make check PKG=js`.

## Commands

```sh
make setup                # install dependencies and the prek git hook
make check                # lint, format check, type check, browser gate
make test                 # pytest; vp test under Node and Bun
make build                # wheels, ESM, CJS, declarations
make generate             # regenerate models from spec/
make check PKG=python     # one package
make check PKG=js
make check PKG=cli
```

Run `make setup` once before the first target.
