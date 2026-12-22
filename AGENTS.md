# Agent guide

This repository is the public SlashInfra SDK: the Python and TypeScript clients, built from the OpenAPI documents in `spec/` and
released independently, and the `si` command-line client.

## Rules

- This is a public project run as one: `@slashinfra/maintainers` owns everything (`CODEOWNERS`), issue forms are the way in for
  outside users, and pull requests are for maintainers only (see `CONTRIBUTING.md`).
- Public, user-facing functions, classes and types need TSDoc or docstrings with an `@example` / `Example:` block. Internal code gets
  no comments.
- Keep dependencies minimal and established. Pin exact tool versions from each project's own release feed (GitHub releases or
  changelog), not only from the registry. No dependency newer than 14 days enters through uv (`exclude-newer` in
  `python/pyproject.toml`) or Bun (`minimumReleaseAge` in `js/bunfig.toml`). Dependabot opens security updates only
  (`.github/dependabot.yml`); a security fix does not wait the 14 days.
- No custom shell or Python scripts. Makefile targets call tools directly; a one-line shell command is fine. `cli/scripts/` is the
  documented exception: the release build and publish, with their verification.
- CI never calls a real API. There are no keys and no hosts in the workflows; contract tests inject the transport.
- Use conventional commits scoped by package: `feat(js): …`, `fix(python): …`.
- Pin every GitHub Action by full commit SHA with a `# vX.Y.Z` comment. Pin every pre-commit hook repository by full commit SHA with
  a `# vX.Y.Z` comment in `.pre-commit-config.yaml`; `make setup` installs the pinned prek (`uvx prek@0.5.12`) and its git hook, and
  hooks run on staged files only.
- Never edit a generated file by hand. Change `spec/` and run `make generate`.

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
