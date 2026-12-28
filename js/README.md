# slashinfra

JavaScript client for the [Slashinfra API and SVM API](https://slashinfra.com/docs). Runs on Node.js 22+, Bun and browsers.

Run agents, apps and databases on Serverless Virtual Machines (SVM) with their own URL, inbox and desktop. An SVM comes with common runtimes, browser tools and coding agents, sleeps when idle and wakes on the next request at the same address. Start with the [Quickstart](https://slashinfra.com/docs/start/quickstart). This package drives it from JavaScript and TypeScript.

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
