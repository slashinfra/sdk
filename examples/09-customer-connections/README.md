# Customer connections

A platform with one project for each customer. The example connects a customer's API key once, attaches it to every VM of that customer with the label `role=agent`, and detaches it again. The key goes only to the host in `hosts`, in the header in `send_as`; no VM ever holds it.

One call changes up to 100 VMs. Each VM is changed on its own, so read `failed`: it names the VMs that were not changed, with an error code. With more than 100 matching VMs the answer has a `next_cursor`; send it with the same labels to continue.

```sh
export SI_API_KEY=si_key_...
export CUSTOMER_API_KEY=...
uv run 09-customer-connections/main.py       # Python; or: bun 09-customer-connections/main.ts
```

```text
attached ['research', 'support']
detached ['research', 'support']
```

The two VMs and the project stay, so the example can run again. A customer who signs in to a service instead of giving a key gets an `authorize_url` from the same `connections.create`.

See [connections](https://slashinfra.com/docs/platform/connections).
