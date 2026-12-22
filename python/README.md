# slashinfra

Python client for the [SlashInfra API](https://slashinfra.com/docs) and the SVM API.

[SlashInfra](https://slashinfra.com) is a cloud for agents: it runs agents, apps and databases on Serverless Virtual Machines (SVMs), full VMs with their own URL, inbox and desktop that come set up with common runtimes, browser tools and coding agents. An SVM sleeps when idle and wakes on the next request at the same address, runs scheduled commands, and can be snapshotted and forked. This package drives it from Python.

## Quickstart

```sh
pip install slashinfra
```

```python
from slashinfra import Slashinfra

si = Slashinfra()  # SI_API_KEY, SI_PROJECT
vm = si.svms.create(name="user-ada")
vm.files.write("/home/user/app.py", "print('hi')")
print(vm.exec(["python3", "app.py"], cwd="/home/user").stdout)
```

`api_key` is the one-string key `si_key_<client id>.<secret>` from the console and falls back to `SI_API_KEY`; an old `si_` key fails with `old_api_key`. The client discovers the authorization server through the API, runs OAuth client credentials, and exchanges a short-lived token for each SVM host. Inside an SVM with no key it uses the guest workload identity instead. `AsyncSlashinfra` exposes the same resources with `await`; both are context managers.

## Development

Run from the repository root:

The package imports generated code before anything else can work: `src/slashinfra/_sync/` is generated from the async sources in `src/slashinfra/_async/`, and `src/slashinfra/_generated/` is copied from `spec/`. Both directories are gitignored, so a fresh clone cannot import `slashinfra` until you run `make unasync` (or `make setup`). Run it after changing `_async/` or `spec/`, and before importing `slashinfra` or running `pytest`, `ruff` or `ty` directly in `python/`; `make setup`, `make check`, `make test` and `make build` run it for you.

```sh
make unasync
cd python && uv sync
make check PKG=python
make test PKG=python
make build PKG=python
make generate PKG=python
```

`src/slashinfra/_models.py` and `src/slashinfra/_fields.py` are generated from `spec/api.openapi.json`; change the spec and rerun `make generate PKG=python` instead of editing them.
