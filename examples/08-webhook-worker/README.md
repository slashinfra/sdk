# Webhook worker

A VM that sleeps until a message arrives on its inbox, handles it with a small script, and goes back to sleep: pay only for what runs. The example installs `hook.py` as a service on port 8080, opens the port with a one-day link, and sets that link as the inbox webhook, so the platform POSTs each message to the handler. It then waits for the VM to sleep, sends one test message (the send wakes the paused VM), and prints the handler's log line.

Elsewhere this is a queue, a container orchestrator and a webhook endpoint to glue them. Here the VM is the worker: the inbox is the queue, the message wakes it, and `auto` sleep ends it about a minute after the work.

The handler holds the port link (a bearer URL for that port) and the webhook secret, and no API key in the VM. The link lasts a day, so rerun the example to mint a new one when it expires. The platform signs each POST with `X-Slashinfra-Signature`; `hook.py` verifies it with the secret `main` writes next to it, as [verify a webhook delivery](https://slashinfra.com/docs/platform/email#verify-a-webhook-delivery) describes.

```sh
export SI_API_KEY=si_key_...
uv run 08-webhook-worker/main.py       # Python; or: bun 08-webhook-worker/main.ts
```

```text
handled: ci: Build 42 is green.
inbox 6f1c0f0e8a@slashinfra.dev: the VM sleeps again when nothing runs
```

See [wake a VM with a message](https://slashinfra.com/docs/agents/triggers) and [sleep and wake](https://slashinfra.com/docs/how/sleep-and-wake).
