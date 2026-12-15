# slashinfra

JavaScript client for the [SlashInfra API and SVM API](https://slashinfra.com/docs). Runs on Node.js 22+, Bun and browsers.

[SlashInfra](https://slashinfra.com) is a cloud for agents: it runs agents, apps and databases on Serverless Virtual Machines (SVMs), full VMs with their own URL, inbox and desktop that come set up with common runtimes, browser tools and coding agents. An SVM sleeps when idle and wakes on the next request at the same address, runs scheduled commands, and can be snapshotted and forked. This package drives it from JavaScript and TypeScript.

## Quickstart

```sh
npm install slashinfra
```

```ts
import { Slashinfra } from "slashinfra";

const client = new Slashinfra({ apiKey: "si_key_..." });
const whoami = await client.whoami();
console.log(whoami);
```

`apiKey` is the one-string key `si_key_<client id>.<secret>` from the console and falls back to `SI_API_KEY` where the runtime provides `process.env`; an old `si_` key fails with `old_api_key`. The client discovers the authorization server through the API, runs OAuth client credentials, and exchanges a short-lived token for each SVM host. Inside an SVM with no key it uses the guest workload identity instead. The `slashinfra/browser` entry builds a grant-scoped `Svm` from an exchanged grant URL; its `terminal()` needs the optional peers `@xterm/xterm` and `@xterm/addon-fit`.

## Development

Run from the repository root. Building needs Node.js 22.18+, 24.11+ or 26+; the published package runs on Node.js 22+.

```sh
cd js && bun install
make check PKG=js
make test PKG=js
make build PKG=js
make generate PKG=js
```

`src/generated/api.ts` is generated from `spec/api.openapi.json`; change the spec and rerun `make generate PKG=js` instead of editing the file.
