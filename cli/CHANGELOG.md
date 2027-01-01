# CLI changelog

## [0.16.1](https://github.com/slashinfra/sdk/compare/cli-v0.16.0...cli-v0.16.1) (2027-01-01)


### Bug Fixes

* **cli:** count SVMs and CI jobs as one install each in usage data ([022d2d1](https://github.com/slashinfra/sdk/commit/022d2d1d5740c8c7429f954b4decdd08b80ea916))

## [0.16.0](https://github.com/slashinfra/sdk/compare/cli-v0.15.0...cli-v0.16.0) (2026-12-31)


### ⚠ BREAKING CHANGES

* snapshots and connections no longer list what uses them

### Features

* **cli:** show the activity of an SVM ([bda7b2a](https://github.com/slashinfra/sdk/commit/bda7b2abf145a11da0a717a4330a2b25635ddf43))
* snapshots and connections no longer list what uses them ([82dceb0](https://github.com/slashinfra/sdk/commit/82dceb0a7f5b7eb33b863499b9b11cb40cef5c5e))

## [0.15.0](https://github.com/slashinfra/sdk/compare/cli-v0.14.0...cli-v0.15.0) (2026-12-29)


### ⚠ BREAKING CHANGES

* a create no longer runs a command

### Features

* a create no longer runs a command ([c816312](https://github.com/slashinfra/sdk/commit/c81631214ad0ab469eebbca1790dd096839bb734))
* access rule put and delete, svms:create and svms:snapshot ([a093b38](https://github.com/slashinfra/sdk/commit/a093b38cf0695a5436c1951f4be02eca990abdf3))

## [0.14.0](https://github.com/slashinfra/sdk/compare/cli-v0.13.0...cli-v0.14.0) (2026-12-28)


### Features

* **cli:** name the coding agent in the usage event ([fb3bb12](https://github.com/slashinfra/sdk/commit/fb3bb12b0716498b9450a45adc5e4614f4cc154e))
* **cli:** sectioned help, examples in usage errors, exit codes and copy with --gitignore ([a3af774](https://github.com/slashinfra/sdk/commit/a3af77432039d2c8e33f20a8ee59ea4315b5fff5))


### Bug Fixes

* apply the ttl of a grant ([a88ca17](https://github.com/slashinfra/sdk/commit/a88ca173701a0c89e5f48bc2f2216838cc0263b9))

## [0.13.0](https://github.com/slashinfra/sdk/compare/cli-v0.12.0...cli-v0.13.0) (2026-12-23)


### Features

* attach connections to many SVMs by label, and API key connections ([7d8f9b4](https://github.com/slashinfra/sdk/commit/7d8f9b420456f4bba548e14359adb74389cd5f49))
* **cli:** connect a service by name and list the services ([8aad699](https://github.com/slashinfra/sdk/commit/8aad699e8e817e6579452b677f3d373e6849dc5e))
* **connections:** list the repositories a GitHub connection reaches ([a7b6495](https://github.com/slashinfra/sdk/commit/a7b6495f2629422228f72ed7eb85b20c3c42014e))


### Bug Fixes

* **cli:** say once that no SVM has a label ([f4d4595](https://github.com/slashinfra/sdk/commit/f4d45957e1992a3b2f5f461cb85aa95dd7ccd404))

## [0.12.0](https://github.com/slashinfra/sdk/compare/cli-v0.11.1...cli-v0.12.0) (2026-12-23)


### Features

* a job start that fails says why ([f42ca50](https://github.com/slashinfra/sdk/commit/f42ca50604fd4a704ff03dd7fd6f554a8431c07b))
* apply a profile to an SVM ([e1d441b](https://github.com/slashinfra/sdk/commit/e1d441b1ac90bdbc13aa40d805ef497f423eba0a))
* **cli:** profile ls and show name the default profile ([97d7bd5](https://github.com/slashinfra/sdk/commit/97d7bd5260cbc8b8c5fde2cc45500aa4f622c873))
* **cli:** si connection and si profile ([1bdb8ad](https://github.com/slashinfra/sdk/commit/1bdb8ade66725199a60d93ea84f706866c5a47b5))
* mcp connections answer their url ([3878908](https://github.com/slashinfra/sdk/commit/38789087dbd3777bf97c466b29aba6d6640b2c87))

## [0.11.1](https://github.com/slashinfra/sdk/compare/cli-v0.11.0...cli-v0.11.1) (2026-12-22)


### Bug Fixes

* **cli:** run on Linux systems without glibc ([ec2cfb9](https://github.com/slashinfra/sdk/commit/ec2cfb984e8a499c5f0530d0252d744c71739ffe))

## [0.11.0](https://github.com/slashinfra/sdk/compare/cli-v0.10.1...cli-v0.11.0) (2026-12-21)


### ⚠ BREAKING CHANGES

* create SVMs from OCI images, local images and Dockerfiles; remove databases

### Features

* **cli:** si svm agent setup, si skill install, and si login with a GitHub or email link ([05a8c16](https://github.com/slashinfra/sdk/commit/05a8c16b078a9942d1c5ecf27911c3b312408eb5))
* create SVMs from OCI images, local images and Dockerfiles; remove databases ([d3d5ae7](https://github.com/slashinfra/sdk/commit/d3d5ae718b417d36f1de02864bab6ede946aadf5))

## [0.10.1](https://github.com/slashinfra/sdk/compare/cli-v0.10.0...cli-v0.10.1) (2026-12-18)


### Bug Fixes

* **cli:** keep the ssh ProxyCommand of si 0.9 working ([fae3121](https://github.com/slashinfra/sdk/commit/fae31212fb61896b11e19cfe46ae50228f0d71df))

## [0.10.0](https://github.com/slashinfra/sdk/compare/cli-v0.9.1...cli-v0.10.0) (2026-12-18)


### ⚠ BREAKING CHANGES

* **cli:** piped output is text; pass --json or set SI_JSON=1 for JSON
* **cli:** SVM commands moved under si svm, si use is si svm default and si ssh setup is si setup ssh; the old forms print the new command.

### Features

* **cli:** add si update --check and download the release notes beside the update without waiting on them ([9c24d04](https://github.com/slashinfra/sdk/commit/9c24d040451e3e0fb2e442987e8c79ab1b087ad9))
* **cli:** move SVM commands under si svm and ssh setup under si setup ([49a55a3](https://github.com/slashinfra/sdk/commit/49a55a3b0261e20dfe7d167dc6b200aed5b3e244))
* **cli:** print JSON only with --json or SI_JSON and name the JSON fields in every help ([bddb623](https://github.com/slashinfra/sdk/commit/bddb623c07e651a15d31cdc93d875e2aa2ac5a22))
* **cli:** print the command index for si and every bare group ([9bdbf3c](https://github.com/slashinfra/sdk/commit/9bdbf3c95e6e276082c54a831a3e7b6414111f61))
* **cli:** read, save, acknowledge, reply to and send inbox messages with si svm inbox ([5e80d1a](https://github.com/slashinfra/sdk/commit/5e80d1a0c570cce3ea1a235f7eb792abe6d39930))
* **cli:** schedule get, project get and rename, branch delete, webhook rotation and usage ([3dea1b6](https://github.com/slashinfra/sdk/commit/3dea1b658cf7a469040220d46623824abfe279af))
* **cli:** si svm get prints everything about one SVM ([384275d](https://github.com/slashinfra/sdk/commit/384275de741a07da865ed6c913710439ab4f8f2f))


### Bug Fixes

* **cli:** describe schemas from the spec in si schema ([cbf78d6](https://github.com/slashinfra/sdk/commit/cbf78d62bfed95b96f5448510239cc42fc382d36))
* **cli:** send feedback to the survey with its question and submission id ([767918c](https://github.com/slashinfra/sdk/commit/767918cafc26bc6cfda185b6046ce6da52aa200b))

## [0.9.1](https://github.com/slashinfra/sdk/compare/cli-v0.9.0...cli-v0.9.1) (2026-12-18)


### Bug Fixes

* **cli:** report a missing or refused login as unauthorized ([7048e1d](https://github.com/slashinfra/sdk/commit/7048e1dd63e5679e56dfb0a8bf79d9079853713f))

## [0.9.0](https://github.com/slashinfra/sdk/compare/cli-v0.8.0...cli-v0.9.0) (2026-12-18)


### Features

* **cli:** confirm deletes and add --yes ([8ac05ca](https://github.com/slashinfra/sdk/commit/8ac05ca938b66cfb833a68a38e8acabfb3cf949c))
* **cli:** name the project, SVM or argument in each error fix ([284b9ec](https://github.com/slashinfra/sdk/commit/284b9ec8b60749dbeaf9e9349cf16ea1a0774d22))
* **cli:** print service JSON and tables from the guest ([a74c543](https://github.com/slashinfra/sdk/commit/a74c543549afc8d7719940388fe91ef9e13f2bb9))
* **cli:** rename service and move the SVM after the verb ([8a34210](https://github.com/slashinfra/sdk/commit/8a34210b60364f567bb5eef419657b53e7b47c44))
* **cli:** resolve name hosts under the saved template as names ([d59db67](https://github.com/slashinfra/sdk/commit/d59db673b37b4707e7c841d1d6827267a4c765d0))
* **cli:** say ssh setup reaches SVMs by name or address ([ab40c93](https://github.com/slashinfra/sdk/commit/ab40c936522b13310ca74c91f9a252cc38bc268b))
* **cli:** unify delete records and job start JSON ([23a7d93](https://github.com/slashinfra/sdk/commit/23a7d93860a7c2a8987a280ba1543f1d10e0bd0a))
* **cli:** unify every failure in one error shape ([cc2090e](https://github.com/slashinfra/sdk/commit/cc2090ee2af426e5c5bee00b3b825948741f8bb7))
* **cli:** wait for a snapshot to become ready ([524b427](https://github.com/slashinfra/sdk/commit/524b427f894514173df7299559b9efc5381c4da5))


### Bug Fixes

* **cli:** no si use hint after si create --default ([a80b8ca](https://github.com/slashinfra/sdk/commit/a80b8ca19340252262c12ba5a777d9b654f0992e))
* **cli:** report local copy path errors as invalid arguments ([e49deb3](https://github.com/slashinfra/sdk/commit/e49deb34ae2b7f798009962cea4eeb28f5e59880))
* **cli:** suggest the command without the leading SVM ([75baf0d](https://github.com/slashinfra/sdk/commit/75baf0d74ee2d1f1bba4e1e8393ff846547aef7f))

## [0.8.0](https://github.com/slashinfra/sdk/compare/cli-v0.7.0...cli-v0.8.0) (2026-12-18)


### Features

* **cli:** add si ssh setup for SVM SSH access ([d40063e](https://github.com/slashinfra/sdk/commit/d40063ef18fe9d5e0d12b7b0dca30103b344be6e))
* **cli:** show SVM names in listing and messages ([179c4c9](https://github.com/slashinfra/sdk/commit/179c4c901cd4ba1280444c8bc9b67f3f569d503b))


### Bug Fixes

* **cli:** add list alias and correct port help text ([e68b58b](https://github.com/slashinfra/sdk/commit/e68b58bf9901fe0873c2be77f7d9245f62f08fb5))
* **cli:** describe the plain link of a public port ([f3ff876](https://github.com/slashinfra/sdk/commit/f3ff876eae1aa69632d21f9bced2b73f84d71a4b))
* **cli:** fill and keep the name cache from list and create answers ([2fee4f0](https://github.com/slashinfra/sdk/commit/2fee4f03c2654c5d342c8e029167bd2d2dbd7019))
* **cli:** make create, rm and job start output answer the question ([12bec16](https://github.com/slashinfra/sdk/commit/12bec1637b457cc3ffabc153bf03ccad30c520fd))
* **cli:** name both operands when si cp has no SVM path ([140a3dc](https://github.com/slashinfra/sdk/commit/140a3dc8109426886dc0cc81210eee2a4a73b790))
* **cli:** parse address labels as a name and a tail ([97f9af0](https://github.com/slashinfra/sdk/commit/97f9af0134044395ddfad3e15a88b02c27bf77d8))
* **cli:** resolve --cwd like si cp and name missing directories ([c3ce7f7](https://github.com/slashinfra/sdk/commit/c3ce7f7b81873960cf406b1437708e6a1267292d))
* **cli:** shorten the idle session paused message ([005c8f5](https://github.com/slashinfra/sdk/commit/005c8f54c684ae9deb89c87169054923d7b8886d))
* **cli:** show the telemetry notice only at a terminal ([88cf016](https://github.com/slashinfra/sdk/commit/88cf016f2a3c9e60dde76b025bccb2a3ecc48b7c))
* **cli:** use doc comments for help text consistently ([88f6c9e](https://github.com/slashinfra/sdk/commit/88f6c9e8c92ecb71a107270423e0dd43fbd2f57f))

## [0.7.0](https://github.com/slashinfra/sdk/compare/cli-v0.6.0...cli-v0.7.0) (2026-12-17)


### Features

* **cli:** a shorter message when the SVM goes to sleep ([f593fd0](https://github.com/slashinfra/sdk/commit/f593fd094cb9c83046b7f4802e11909155014152))
* **cli:** si port open prints the link ([4ca121f](https://github.com/slashinfra/sdk/commit/4ca121fe2849ebf25d65108f4285d1fed4519879))
* **cli:** SVM host names in commands and their output ([83689b3](https://github.com/slashinfra/sdk/commit/83689b32a5c86bdb2c5f9183fdb711820db9adb5))


### Bug Fixes

* **cli:** link the CLI reference when no command matches ([c09aaac](https://github.com/slashinfra/sdk/commit/c09aaac6d79a51e03523c3b9a1d001db578cd7ba))

## [0.6.0](https://github.com/slashinfra/sdk/compare/cli-v0.5.0...cli-v0.6.0) (2026-12-16)


### Features

* **cli:** create with labels ([684428f](https://github.com/slashinfra/sdk/commit/684428f5825bedf035ccc1d23e8a422a43dec29a))
* key permissions in whoami output and access rule types ([457d7b1](https://github.com/slashinfra/sdk/commit/457d7b10781816d481194f10ba15bf9aaa756a68))
* one machines token per credential for every SVM host ([cc52f7a](https://github.com/slashinfra/sdk/commit/cc52f7a83536b13cf9171be163528100aee7a935))


### Bug Fixes

* **cli:** clean up generated shells in one detached request ([df8645d](https://github.com/slashinfra/sdk/commit/df8645d6b6b3a582a9f59a66dc475ad67bb475e6))
* **cli:** reuse the HTTP client's TLS verifier for terminal connections ([8cec292](https://github.com/slashinfra/sdk/commit/8cec292c42db056565f2547a441a50dbc43e7e68))
* retry rate limits and cap retry delays ([af8c216](https://github.com/slashinfra/sdk/commit/af8c216af08da9253d8859ec8af167afcc4186d5))

## [0.5.0](https://github.com/slashinfra/sdk/compare/cli-v0.4.0...cli-v0.5.0) (2026-12-16)


### Features

* **cli:** a login ends only after 30 days without use ([d3062f6](https://github.com/slashinfra/sdk/commit/d3062f66b91ca28b5100b5fd299bb97f995e8fde))
* **cli:** SI_TIMING phase timing and SI_DIAG ([275e978](https://github.com/slashinfra/sdk/commit/275e97866ecbe09c3f1c8355e13f86c984a495e9))


### Bug Fixes

* **cli:** serialize credential refresh across processes ([a596d11](https://github.com/slashinfra/sdk/commit/a596d1108ab310a941822ceb4ad6bf6fffe56f1b))


### Performance Improvements

* **cli:** resolve a machine's host without a control call ([38a4b58](https://github.com/slashinfra/sdk/commit/38a4b5851de1712b7d87f8c3ed2b5af0b1ef8108))
* **cli:** reuse API-key tokens across commands ([5bc3e8a](https://github.com/slashinfra/sdk/commit/5bc3e8a89eddb04193cd2d41f34e17c5e11bccd5))
* **cli:** send telemetry from the background job, never on exit ([f404f14](https://github.com/slashinfra/sdk/commit/f404f148d6b1e4ebfcad96b605984182966d6b23))
* **cli:** si shell opens one connection ([bd5663b](https://github.com/slashinfra/sdk/commit/bd5663bc1cae3043f4b45667394e28aa8c714edb))
* **cli:** start si shell with one fewer round trip ([63d0960](https://github.com/slashinfra/sdk/commit/63d096053fc094cfac1536b337d594ac509d0aa8))

## 0.4.0

First public release.

- `si login` runs the OAuth 2.1 device grant for a Bearer access token and a rotating refresh token. In a terminal it opens the browser and waits for approval; without a terminal it prints the link for an agent to hand over and exits 75, and a later `si login` finishes the login. `--json` reports `pending`, `logged_in` or `access_denied`. `--key` and `--key-stdin` are removed.
- `si` keeps the tokens in `~/.config/si/credentials.json` (mode 0600, written atomically), refreshes 60 s before expiry, exchanges and caches one token per SVM host until 60 s before its expiry, and ends a login after 30 days. `config.json` no longer holds a key; a leftover 0.2.x key is ignored and dropped on the next write.
- `si logout` revokes the refresh token and deletes the credentials file; a failed revoke still logs out locally and exits 1. `si whoami` replaces `si auth whoami` and `si auth` is removed.
- `SI_API_KEY` takes the new one-string key (`si_<client_id>.<secret>`) and runs client credentials with Bearer tokens; a 0.2.x key is refused with a message to create a new one. Inside an SVM with no login and no key, `si` uses the SVM workload token through the JWT bearer grant.

## 0.2.0

- `si shell` keeps its shell: a dropped connection reattaches the same shell, so a full-screen program and its state survive. Closing the window or `exit` ends it; if `si` cannot finish (the laptop sleeps), it prints how to resume it with `si shell <svm> --name <name>`, and the SVM ends an unattended shell after an hour. `si shell` names the detached shells it finds, and `--program` keeps the plain shell.
- `si svm terminal ls|new|read|send|keys|kill|rm` manage the SVM's persistent terminals.
- `si create --get-or-create` returns the SVM with that name or creates it (it replaces `--if-absent`).
- `si cp` to a missing remote directory says which directory is missing and the `mkdir` that creates it, instead of "SVM not found"; a missing remote file says "no such file".
- Tab completion of `~/` paths keeps them expandable in zsh.
- After a lost connection `si shell` turns off the mouse, focus, paste and keyboard modes that a full-screen program left on, and Ctrl+C works when the terminal uses the kitty keyboard protocol.
- `si agent` runs agents through the SVM's `agent` program; its output is unchanged.

## 0.1.4

- `si svm inbox wake [<svm>] on|off` sets whether a new message wakes the SVM.
- `si org project rules <project>` prints a project's access rules, and `--set <file|->` replaces them with a `{"rules": [...]}` file.

## 0.1.3

- `si shell` no longer freezes when its SVM goes to sleep: it ends with "si: build-1 went to sleep; run si shell build-1 to wake it, or add --keep-awake to keep it awake". A connection that sends nothing for 75 s reconnects.
- `si shell --keep-awake` keeps the SVM awake while the shell is open, also when it is idle.
- `si cp` works like `scp` with folders: a copy into an existing folder keeps the source's name, for one file and for `-r`, in both directions. A missing local file names its path, and `si cp --help` shows examples.
- Tab completes `si cp` paths (local, and remote on a running SVM), SVM names, `--toolsets` after a comma, and most flag values.
- `si update` prints what changed in the new version.

## 0.1.2

- `si exec` no longer hangs in a script, a CI step or a service whose standard input stays open: it reads standard input only from a pipe or a file.
- A refusal from an SVM host keeps its code: a burst of dedicated creates prints "No dedicated core is free right now." (`dedicated_capacity`) instead of `the request failed (internal)`.

## 0.1.1

- A smaller download: the release binary is about a third smaller, and the installer fetches a gzip copy of about 2.9 MB.
- The installer shows what it will install and change, asks before it starts when you run it from a terminal, shows a progress bar, and lets a slow download finish.

## 0.1.0

The first public release of `si`.

- Start: `login` (browser, SSH-friendly device code, or `--key-stdin`), `create`, `ls`, `use`.
- Work in an SVM: `shell`, `exec`, `cp`, `job`, `agent`, `port` (open, close, links, `forward`).
- Manage: `rm`, `svm` (start, stop, pause, wait, sleep, desktop, services, schedules, inbox, grants), `snapshot`.
- Account: `auth` (logout, whoami), `org` (projects, secrets, SSH keys, profiles, connections, databases, audit), `update`.
- No SVM id needed when the project has one SVM or a default is set; tab completion of SVMs and projects.
- JSON output when piped, one-line JSON errors with a code and a hint, and exit codes by failure kind.
- `si agent run` gives the agent full access inside the SVM; a limit error names how to free a slot; `org` subcommands use `ls` and `rm`.
- A daily update notice, and `si update` with verified, atomic replacement.
- GitHub in one step: `si create --github`, `si svm github`, `--github` on profiles, and `si org connection add github` waits for the approval.
