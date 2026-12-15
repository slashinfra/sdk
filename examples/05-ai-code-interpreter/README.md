# AI code interpreter

Claude answers a data question by writing Python, and every snippet runs in a throwaway VM instead of your machine or your server. The `run_python` tool writes the snippet to the VM, runs it there with a 30-second cap and returns stdout and stderr; the loop repeats until Claude stops asking for the tool, then the chart it saved is read back with `files.read`. A sandbox service, a queue and tool glue would be a few hundred lines elsewhere.

The VM is scoped (`with si.svms.create() as vm`), so leaving the block deletes it and everything Claude wrote. The host holds the Anthropic key; a snippet sees nothing of your machine, only the VM's own disk and network, and the VM is gone afterwards.

```sh
export ANTHROPIC_API_KEY=sk-ant-...
export SI_API_KEY=si_key_...
uv run 05-ai-code-interpreter/main.py       # Python; or: bun 05-ai-code-interpreter/main.ts
```

```text
AAPL grew the most: from $25.94 in January 2000 to $223.02 in March 2010, about 8.6x; Microsoft was roughly flat.
<?xml version="1.0" encoding="utf-8" standalone="no"?>
```

See [commands and jobs](https://slashinfra.com/docs/platform/commands-and-jobs) and [files](https://slashinfra.com/docs/platform/files).
