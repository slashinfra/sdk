## Rules

Output is text unless `--json` is given or `SI_JSON=1`. A streaming command prints its output as it arrives. `si <command> --help` names the flags, examples and output fields; `--json` prints one JSON value.

Every error is one report on stderr: `error: <message> (<code>)`, then `fix:` what to do, `next:` the command to run when one is known, and `docs:` a link. With `--json` it is one JSON object with `error`, `code`, `fix`, `docs`, plus `next` and `field` when present. Run the `fix` or the `next` command.

| Exit | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Failure not covered by another code |
| 2 | Usage error: bad arguments, or no SVM to choose |
| 3 | Not signed in, login denied or expired, or the key lacks access |
| 4 | Not found |
| 5 | Plan limit |
| 75 | Login pending, busy, or connection lost: hand both login links to the user and rerun `si login`, or retry |
| 124 | Timeout |

`si login` signs in with the browser. Without a terminal it prints a GitHub link and an email link on stderr and exits 75: give the user both links exactly as printed (either one signs in or creates an account), wait for approval, then run `si login` again until it exits 0. Never ask the user for an API key or put one on the command line. Scripts and CI set `SI_API_KEY` to a `si_key_…` key; inside an SVM with no key or saved login, `si` uses the SVM's own identity.

## Common tasks

### 1. Create an SVM and run a command in it

`si svm create --name web --default` creates the SVM and makes it the default, so later commands can omit `[SVM]`. Long work runs in a background job and keeps running after the session ends: `si svm job start` prints the job id, `si svm job wait` exits with its code, and `si svm job logs --follow` follows its output.

```sh
si login
si svm create --name web --default
si svm exec -- uname -a
si svm job start -c 'npm run build'
si svm job wait 1
si svm job logs --follow 1
```

### 2. Put a repo or files on an SVM and get them back

`si svm cp` copies one file, or a directory with `-r`. `si setup ssh` adds the SSH config block so `ssh`, `scp`, `rsync` and `git` reach an SVM by its host name. An SVM gets only the SSH keys chosen at create, so when `si org ssh-key ls` lists keys, create SVMs with `--ssh-key all`. A key added later reaches no existing SVM: append it there with `si svm exec <svm> -c 'mkdir -p -m 700 ~/.ssh && cat >> ~/.ssh/authorized_keys' < ~/.ssh/id_ed25519.pub`.

```sh
si svm cp -r ./app web:/home/user/app
si svm cp web:/home/user/app/build ./build
si setup ssh
git clone web.slashinfra.dev:/home/user/app ./app-from-svm
```

### 3. Serve a port and share its address

Keep a long-running program up with `si svm service add`. `si svm port open` publishes the port at an HTTPS address, for members and link holders by default or with `--public` for anyone. `si svm port url` mints a link with an expiry, and `si svm port forward` reaches the port on localhost.

```sh
si svm service add webapp --port 3000 -- npm start
si svm port open 3000 --public
si svm port url 3000 --ttl 1h
si svm port forward 3000
```

### 4. Run a coding agent on an SVM, follow it and resume it

`si svm agent run` starts `claude`, `codex` or `opencode` in the SVM and streams the answer; `--cwd` sets the working directory. `si svm agent sessions` lists the sessions, `si svm agent attach` resumes one in a terminal, and `si svm agent send` sends it the next prompt.

```sh
si svm agent run web --agent claude --cwd /home/user/app -- 'Run the tests.'
si svm agent sessions web
si svm agent attach web <session>
si svm agent send web <session> -- 'Fix the failure.'
```

### 5. Snapshot or fork an SVM

`si svm snapshot create` captures the disk. `si svm create --snapshot` creates an SVM from a snapshot, and `si svm create --fork` creates one from another SVM's current disk.

```sh
si svm snapshot create web --name base
si svm create --name fork --fork web
si svm create --name from-base --snapshot base
```

### 6. Set up the agents in an SVM

Copies your skills and memories, sends API keys through the vault, and runs each agent's own login in your terminal.

```sh
si svm agent setup web
```

## More

`si <group>` prints the commands in a group, such as `si svm` or `si org`. Read the full reference at https://slashinfra.com/docs/cli.
