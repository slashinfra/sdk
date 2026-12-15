# Per-user workspaces

Every signed-in user of a web app gets a persistent VM that sleeps when idle, reached from the browser. Replace a per-user container fleet and a websocket proxy with one `getOrCreate` per user and one grant: `/u/<name>` returns a one-hour terminal grant for the user's VM, and the page attaches to its kept `shell` terminal with `Svm.fromGrant` and `vm.terminal`.

The page holds a grant for `GET /bin/terminal` only. It cannot read files, run commands or mint another grant, and it expires after 15 minutes; the platform's gate refuses everything else before the request reaches the VM.

```sh
export SI_API_KEY=si_key_...
uv run 01-per-user-workspaces/server.py       # Python; or: bun 01-per-user-workspaces/server.ts
# open http://localhost:3000/u/ada twice: the second visit finds the same VM
```

```text
http://localhost:3000
workspace-ada: 6f1c0f0e8a terminal grant until 1795963173000
```

See [give VMs to your users](https://slashinfra.com/docs/build/give-vms-to-your-users) and [grants](https://slashinfra.com/docs/platform/grants).
