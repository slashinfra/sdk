# Software factory

A list of issues against one repo becomes finished patches in parallel. It prepares one base VM with a small demo repo and its `pytest` install, snapshots it once, then creates one fork per issue from that snapshot: each fork has its own copy of the disk, a coding agent fixes its issue there, and the task's test and `git diff` are collected into `patches/<issue>.diff` with pass/fail and wall time. The snapshot and the forks go at the end, so a rerun prepares the same state again. Replacing a queue, a container orchestrator and an agent runner takes one snapshot and one fork per task; the repo can be any project.

The project needs the Anthropic key as a SlashInfra secret, so the agents in the forks reach the model through the key vault: create the secret and its injection at [secrets](https://slashinfra.com/docs/platform/secrets). The agent can be `claude`, `codex` or `opencode`; the example runs `claude`.

```sh
export SI_API_KEY=si_key_...
uv run 06-software-factory/main.py       # Python; or: bun 06-software-factory/main.ts
ls 06-software-factory/patches
```

```text
add: pass in 42s
slugify: pass in 51s
word_count: pass in 47s
```

See [software factory](https://slashinfra.com/docs/build/software-factory) and [snapshots](https://slashinfra.com/docs/platform/snapshots).
