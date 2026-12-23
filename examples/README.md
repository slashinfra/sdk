# Examples

Nine use cases in Python and TypeScript. Each folder has one `main.py` and one `main.ts` doing the same thing (the four web examples have `server.py`, `server.ts` and an `index.html`), in the shortest code that does the real work. They are not production code: no error handling, no cleanup beyond deleting what the example created, and a fixed VM name so every run can run again. `SI_API_KEY` comes from the environment through the SDK default.

Run one from this folder:

```sh
export SI_API_KEY=si_key_...
uv run 08-webhook-worker/main.py      # Python
bun 08-webhook-worker/main.ts         # Bun, or: node 08-webhook-worker/main.ts on Node 22.18+
```

The web examples serve a page on http://localhost:3000: `uv run 01-per-user-workspaces/server.py` or `bun 01-per-user-workspaces/server.ts`. The pages load `slashinfra/browser` from esm.sh at the published js version, which each page names in its `slashinfra-version` meta tag; release-please keeps that pin in step with the package. The TypeScript examples import the SDK from `../js`; run `make build PKG=js` once before `node` (Bun reads the SDK sources through `tsconfig.json` paths).

`make setup` installs both projects, `make check PKG=examples` lints, formats and type-checks them. CI never calls a real API; run the examples by hand against your deployment.

| #   | Example                                                     | What it shows                                                                                                                                                                                                                           | Replaces                                               |
| --- | ----------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| 01  | [`per-user-workspaces`](01-per-user-workspaces/README.md)   | Every signed-in user gets a persistent VM that sleeps when idle; `/u/<name>` returns a one-hour terminal grant and the page attaches to it. [Python](01-per-user-workspaces/server.py) · [TypeScript](01-per-user-workspaces/server.ts) | A per-user container fleet and a websocket proxy.      |
| 02  | [`app-builder`](02-app-builder/README.md)                   | A prompt starts a coding agent in a kept terminal; the page watches the agent live and shows the app it built on port 3000. [Python](02-app-builder/server.py) · [TypeScript](02-app-builder/server.ts)                                 | A build queue, a sandbox per build and a log stream.   |
| 03  | [`code-playground`](03-code-playground/README.md)           | A textarea and a Run button; two one-request grants let the page write one file and run it, and nothing else. [Python](03-code-playground/server.py) · [TypeScript](03-code-playground/server.ts)                                       | A container per session and a code runner service.     |
| 04  | [`live-desktop`](04-live-desktop/README.md)                 | The backend drives the VM's Chromium with Playwright while the page embeds the live desktop in an iframe. [Python](04-live-desktop/server.py) · [TypeScript](04-live-desktop/server.ts)                                                 | VNC plumbing and a browser farm.                       |
| 05  | [`ai-code-interpreter`](05-ai-code-interpreter/README.md)   | Claude answers a data question with `run_python` tool calls that run in a throwaway VM; the chart is read back. [Python](05-ai-code-interpreter/main.py) · [TypeScript](05-ai-code-interpreter/main.ts)                                 | A sandbox service and the tool glue.                   |
| 06  | [`software-factory`](06-software-factory/README.md)         | One prepared base VM, one fork per issue, one coding agent per fork; tests, diffs and wall time per patch. [Python](06-software-factory/main.py) · [TypeScript](06-software-factory/main.ts)                                            | A queue, a container orchestrator and an agent runner. |
| 07  | [`evals`](07-evals/README.md)                               | A SWE-bench-style dataset; every case runs in a fresh fork of one prepared base, with a grader and a pass rate. [Python](07-evals/main.py) · [TypeScript](07-evals/main.ts)                                                             | An image per case and teardown between cases.          |
| 08  | [`webhook-worker`](08-webhook-worker/README.md)             | A VM sleeps until a message arrives on its inbox, handles it with a script and idles again. [Python](08-webhook-worker/main.py) · [TypeScript](08-webhook-worker/main.ts)                                                               | A queue, a worker fleet and a webhook endpoint.        |
| 09  | [`customer-connections`](09-customer-connections/README.md) | One project for each customer; an API key is attached to every VM with a label in one call, and no VM holds it. [Python](09-customer-connections/main.py) · [TypeScript](09-customer-connections/main.ts)                               | A secret store and a deploy to every worker.           |

The examples that start a coding agent (02, 06, 07) need the Anthropic key as a SlashInfra secret, so the agent in the VM reaches the model through the key vault; [secrets](https://slashinfra.com/docs/platform/secrets) creates the secret and its injection. The agent can be `claude`, `codex` or `opencode`. Example 05 needs `ANTHROPIC_API_KEY` on the host, where the Anthropic SDK runs; example 04 uses the `playwright` (Python) or `playwright-core` (TypeScript) that `make setup` installs.

The rest of the documentation lives at [slashinfra.com/docs](https://slashinfra.com/docs).
