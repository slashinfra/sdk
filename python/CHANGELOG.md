# Changelog

All notable changes to this package are documented here. Releases are managed by release-please.

## [0.10.0](https://github.com/slashinfra/sdk/compare/python-v0.9.0...python-v0.10.0) (2026-12-31)


### ⚠ BREAKING CHANGES

* snapshots and connections no longer list what uses them

### Features

* **python:** list the activity of an SVM ([cc3dc28](https://github.com/slashinfra/sdk/commit/cc3dc28474a12622395ca6ad0b9313e64f770c21))
* snapshots and connections no longer list what uses them ([82dceb0](https://github.com/slashinfra/sdk/commit/82dceb0a7f5b7eb33b863499b9b11cb40cef5c5e))

## [0.9.0](https://github.com/slashinfra/sdk/compare/python-v0.8.1...python-v0.9.0) (2026-12-30)


### ⚠ BREAKING CHANGES

* a create no longer runs a command

### Features

* a create no longer runs a command ([c816312](https://github.com/slashinfra/sdk/commit/c81631214ad0ab469eebbca1790dd096839bb734))
* access rule put and delete, svms:create and svms:snapshot ([a093b38](https://github.com/slashinfra/sdk/commit/a093b38cf0695a5436c1951f4be02eca990abdf3))


### Documentation

* one description on the three package pages ([18c66d4](https://github.com/slashinfra/sdk/commit/18c66d430e52a82018cf3bcea6d33e1a0e210a33))

## [0.8.1](https://github.com/slashinfra/sdk/compare/python-v0.8.0...python-v0.8.1) (2026-12-28)


### Bug Fixes

* apply the ttl of a grant ([a88ca17](https://github.com/slashinfra/sdk/commit/a88ca173701a0c89e5f48bc2f2216838cc0263b9))

## [0.8.0](https://github.com/slashinfra/sdk/compare/python-v0.7.0...python-v0.8.0) (2026-12-23)


### Features

* attach connections to many SVMs by label, and API key connections ([7d8f9b4](https://github.com/slashinfra/sdk/commit/7d8f9b420456f4bba548e14359adb74389cd5f49))
* **connections:** list the repositories a GitHub connection reaches ([a7b6495](https://github.com/slashinfra/sdk/commit/a7b6495f2629422228f72ed7eb85b20c3c42014e))

## [0.7.0](https://github.com/slashinfra/sdk/compare/python-v0.6.0...python-v0.7.0) (2026-12-23)


### Features

* a job start that fails says why ([f42ca50](https://github.com/slashinfra/sdk/commit/f42ca50604fd4a704ff03dd7fd6f554a8431c07b))
* apply a profile to an SVM ([e1d441b](https://github.com/slashinfra/sdk/commit/e1d441b1ac90bdbc13aa40d805ef497f423eba0a))
* connection permissions and types ([84051c6](https://github.com/slashinfra/sdk/commit/84051c61ba45d10733c6fe00a95a65de6ded2292))
* connections and attachments in the Python and JavaScript clients ([b8dbe9f](https://github.com/slashinfra/sdk/commit/b8dbe9f5356003586f130e29c9d7620489d17d29))
* mcp connections answer their url ([3878908](https://github.com/slashinfra/sdk/commit/38789087dbd3777bf97c466b29aba6d6640b2c87))

## [0.6.0](https://github.com/slashinfra/sdk/compare/python-v0.5.0...python-v0.6.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* create SVMs from OCI images, local images and Dockerfiles; remove databases

### Features

* **cli:** si svm agent setup, si skill install, and si login with a GitHub or email link ([05a8c16](https://github.com/slashinfra/sdk/commit/05a8c16b078a9942d1c5ecf27911c3b312408eb5))
* component descriptions in the API spec and generated clients ([a4c9d4d](https://github.com/slashinfra/sdk/commit/a4c9d4d6fec0fae960436f4961746b442d141143))
* create SVMs from OCI images, local images and Dockerfiles; remove databases ([d3d5ae7](https://github.com/slashinfra/sdk/commit/d3d5ae718b417d36f1de02864bab6ede946aadf5))
* **python:** SVM mailbox methods and si.self.get ([555bf48](https://github.com/slashinfra/sdk/commit/555bf488bfa8e396a2968a627278ba9c97b21032))
* SvmDetail, mailbox routes by reference and message permissions in the generated clients ([04b45e2](https://github.com/slashinfra/sdk/commit/04b45e2b6139cfd624c649a5307daca3111855f8))

## [0.5.0](https://github.com/slashinfra/sdk/compare/python-v0.4.0...python-v0.5.0) (2026-12-18)


### Features

* project_required in the generated clients ([0c1bd17](https://github.com/slashinfra/sdk/commit/0c1bd17e26e07cc77932b107f59427a7af4141c0))

## [0.4.0](https://github.com/slashinfra/sdk/compare/python-v0.3.0...python-v0.4.0) (2026-12-18)


### Features

* list and sign out sessions ([813065e](https://github.com/slashinfra/sdk/commit/813065ebb7818b1df6f3528556f25aeca6ae641c))
* sessions and SVM names in the generated clients ([b907475](https://github.com/slashinfra/sdk/commit/b90747537e8ba98a1d5a74403589e2afe3a04960))

## [0.3.0](https://github.com/slashinfra/sdk/compare/python-v0.2.0...python-v0.3.0) (2026-12-17)


### Features

* add audit actors to both SDKs ([0f280ab](https://github.com/slashinfra/sdk/commit/0f280ab0b0af44d3ec979cfed318ac0305b2dc86))
* add MCP connection methods to both SDKs ([02759ac](https://github.com/slashinfra/sdk/commit/02759acc6274ffa59bf134e415f0f31656619c16))
* add the audit resource filter to both SDKs ([7e07039](https://github.com/slashinfra/sdk/commit/7e070397ef7fec8e7c9ccacf030cb513230c3dfc))
* add the commands resource to both SDKs ([a64d250](https://github.com/slashinfra/sdk/commit/a64d2503e78b10d6a1369a2365ac1a92a82d9c69))
* **python:** expose the SVM host name ([b49c485](https://github.com/slashinfra/sdk/commit/b49c48505bdf898623bd3a5782d5ff93a1616075))

## [0.2.0](https://github.com/slashinfra/sdk/compare/python-v0.1.1...python-v0.2.0) (2026-12-16)


### Features

* key permissions in whoami output and access rule types ([457d7b1](https://github.com/slashinfra/sdk/commit/457d7b10781816d481194f10ba15bf9aaa756a68))
* one machines token per credential for every SVM host ([cc52f7a](https://github.com/slashinfra/sdk/commit/cc52f7a83536b13cf9171be163528100aee7a935))


### Bug Fixes

* retry rate limits and cap retry delays ([af8c216](https://github.com/slashinfra/sdk/commit/af8c216af08da9253d8859ec8af167afcc4186d5))

## 0.1.1 (2026-12-15)

First public release.

- API keys are OAuth confidential clients (`si_key_<client id>.<secret>` from the console). The client discovers the authorization server through the API's RFC 9728 document and RFC 8414 metadata, runs the client credentials grant with `client_secret_basic`, and renews its Bearer token 60 seconds before expiry. An old `si_` key fails with `old_api_key` and the fix to create a new key.
- Inside an SVM with no API key, the guest identity program (`si-identity --audience <issuer>/oauth2/token`) supplies a workload assertion for the JWT bearer grant (`client_id=svm`).
- SVM host calls (exec, files, jobs, terminals, desktop, browser) exchange a Bearer token for `https://<host>`, cached per host until 60 seconds before expiry.
- `vm.grants.create` and `vm.grants.terminal` now exchange a token with RFC 9396 `authorization_details` (`type: si_svm`) and return a `Grant` with `url`, `token` and `expires_at`; a grant lives at most 15 minutes and a longer `ttl` raises `SlashinfraError` with code `invalid_ttl` before any request. `vm.grants.revoke(grant)` revokes the token with RFC 7009 and replaces `revoke_all()`, which is removed.
- `Svm.from_grant(url, refresh=)` and `AsyncSvm.from_grant(url, refresh=)` keep their shape; an exchanged grant URL works with the grant-scoped clients.
