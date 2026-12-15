# Evals

A SWE-bench-style harness: a small dataset of cases (a task and a grader command), one prepared base VM with a demo repo and `pytest`, and every case in a fresh fork of that base, so each starts from the identical state. The system under test is a coding agent whose model id comes from `EVAL_MODEL`; after it acts, the grader runs in the same VM and the table reports pass/fail and wall time, then the pass rate. Elsewhere this is a Docker image per case, a teardown script and a result parser; here reruns start from the same state and the cases can run in any order.

The project needs the Anthropic key as a SlashInfra secret, so the agent in the fork reaches the model through the key vault: create the secret and its injection at [secrets](https://slashinfra.com/docs/platform/secrets). The agent can be `claude`, `codex` or `opencode`; the example runs `claude`, and the model id is the `ANTHROPIC_MODEL` of the VM, taken from `EVAL_MODEL` when the base is first created (delete the `evals-<model>` VM to change it).

```sh
export SI_API_KEY=si_key_...
export EVAL_MODEL=claude-opus-5-5
uv run 07-evals/main.py       # Python; or: bun 07-evals/main.ts
```

```text
model claude-opus-5-5
add            pass     38s
slugify        pass     44s
word_count     fail     41s
pass rate 2/3
```

See [agent evals](https://slashinfra.com/docs/build/agent-evals) and [snapshots](https://slashinfra.com/docs/platform/snapshots).
