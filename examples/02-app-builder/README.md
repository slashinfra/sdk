# App builder

Lovable and Bolt turn a prompt into a running app; this is the whole backend of one. It starts a coding agent in the user's VM in a kept terminal named by the run ("build a todo app on port 3000") and shares port 3000 when the agent finishes. The page attaches to that terminal with `vm.terminal(element, { name })` so the user watches the agent work live, and it sets the iframe to the shared port once the backend reports the run finished. Elsewhere: a job queue, a sandbox per build and a websocket bridge to the log stream.

The page holds a grant for `GET /bin/terminal` only (`grants.terminal`): it can attach to the VM's terminals but cannot run commands, read files or mint another grant, and it expires after 15 minutes. The iframe loads the app's authenticated port link, not the VM's API.

The project needs the Anthropic key as a SlashInfra secret, so the agent in the VM reaches the model through the key vault: create the secret and its injection at [secrets](https://slashinfra.com/docs/platform/secrets). The agent can be `claude`, `codex` or `opencode`; the example runs `claude`.

```sh
export SI_API_KEY=si_key_...
uv run 02-app-builder/server.py       # Python; or: bun 02-app-builder/server.ts
# open http://localhost:3000
```

```text
http://localhost:3000
app: https://3000-6f1c0f0e8a.slashinfra.dev/?si_access=...
```

See [app builder](https://slashinfra.com/docs/build/app-builder) and [agent sessions](https://slashinfra.com/docs/platform/agent-sessions).
