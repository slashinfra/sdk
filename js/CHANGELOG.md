# Changelog

All notable changes to this package are documented here. Releases are managed by release-please.

## 0.1.1 (2026-12-15)

First public release.

- API keys are OAuth confidential clients (`si_key_<client id>.<secret>` from the console). The client discovers the authorization server through the API's RFC 9728 document and RFC 8414 metadata, runs the client credentials grant with `client_secret_basic`, and renews its Bearer token 60 seconds before expiry. An old `si_` key fails with `old_api_key` and the fix to create a new key.
- Inside an SVM with no API key, the guest identity program (`si-identity --audience <issuer>/oauth2/token`) supplies a workload assertion for the JWT bearer grant (`client_id=svm`).
- SVM host calls (exec, files, jobs, terminals, desktop, browser) exchange a Bearer token for `https://<host>`, cached per host until 60 seconds before expiry.
- `vm.grants.create` and `vm.grants.terminal` now exchange a token with RFC 9396 `authorization_details` (`type: si_svm`) and return `{ url, token, expires_at }`; a grant lives at most 15 minutes and a longer `ttl` throws `invalid_ttl` before any request. `vm.grants.revoke(grant)` revokes the token with RFC 7009 and replaces `revokeAll()`, which is removed.
- `Svm.fromGrant(url, { refresh })` and `Svm.from_grant(url, refresh=)` keep their shape; an exchanged grant URL works with the browser and grant-scoped clients.
