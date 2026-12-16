# Changelog

All notable changes to this package are documented here. Releases are managed by release-please.

## [0.2.0](https://github.com/slashinfra/sdk/compare/js-v0.1.1...js-v0.2.0) (2026-12-16)


### Features

* key permissions in whoami output and access rule types ([457d7b1](https://github.com/slashinfra/sdk/commit/457d7b10781816d481194f10ba15bf9aaa756a68))
* one machines token per credential for every SVM host ([cc52f7a](https://github.com/slashinfra/sdk/commit/cc52f7a83536b13cf9171be163528100aee7a935))


### Bug Fixes

* **js:** do not resend a stream body after an invalid token ([c150260](https://github.com/slashinfra/sdk/commit/c15026007c5dcead9f73e6b7ff303bb8e9185865))
* retry rate limits and cap retry delays ([af8c216](https://github.com/slashinfra/sdk/commit/af8c216af08da9253d8859ec8af167afcc4186d5))

## 0.1.1 (2026-12-15)

First public release.

- API keys are OAuth confidential clients (`si_key_<client id>.<secret>` from the console). The client discovers the authorization server through the API's RFC 9728 document and RFC 8414 metadata, runs the client credentials grant with `client_secret_basic`, and renews its Bearer token 60 seconds before expiry. An old `si_` key fails with `old_api_key` and the fix to create a new key.
- Inside an SVM with no API key, the guest identity program (`si-identity --audience <issuer>/oauth2/token`) supplies a workload assertion for the JWT bearer grant (`client_id=svm`).
- SVM host calls (exec, files, jobs, terminals, desktop, browser) exchange a Bearer token for `https://<host>`, cached per host until 60 seconds before expiry.
- `vm.grants.create` and `vm.grants.terminal` now exchange a token with RFC 9396 `authorization_details` (`type: si_svm`) and return `{ url, token, expires_at }`; a grant lives at most 15 minutes and a longer `ttl` throws `invalid_ttl` before any request. `vm.grants.revoke(grant)` revokes the token with RFC 7009 and replaces `revokeAll()`, which is removed.
- `Svm.fromGrant(url, { refresh })` and `Svm.from_grant(url, refresh=)` keep their shape; an exchanged grant URL works with the browser and grant-scoped clients.
