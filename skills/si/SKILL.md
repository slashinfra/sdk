---
name: si
description: "Use before any si command and for any /infra or slashinfra task: run something in the cloud, give an agent its own computer, create an SVM (a cloud Linux machine), run commands, copy a repo, keep a server up, share a URL, run Claude Code, Codex or OpenCode remotely, snapshot, fork or schedule. Has every si command, so you never walk --help."
metadata:
  version: 0.11.1
---

# si

An SVM is a Linux computer in the cloud that comes set up for agents. It keeps its disk, sleeps when idle and wakes on the next command. `si` creates SVMs and works in them.

## Start here

1. `si whoami` tells who is signed in. Exit 3 means nobody: run `si login` (see Sign in).
2. `si svm ls` lists the SVMs. Use the one that the user means. Create one only when none fits.
3. Name the SVM in every command: `si svm exec web -- ls`. Without a name, `si` uses the SVM of `si svm default`, the project's only SVM, or the SVM it runs inside.
4. Add `--json` when you read a value from the output. Read text output otherwise.
5. When something fails or surprises you, fix it, then send `si feedback` (see Feedback).

## What the user asks, and what to run

| The user says | Run |
| --- | --- |
| "Give me a machine", "run this in the cloud" | `si svm create --name web`, then `si svm exec web -- <program>` |
| "Put this repo on it" | `si svm cp -r --gitignore . web:/home/user/app` |
| "Run the tests there" | `si svm exec web --cwd /home/user/app -- npm test` |
| "Start the build and tell me when it is done" | `si svm job start web -c 'npm run build'`, then `si svm job wait web 1` |
| "Keep the server running" | `si svm service add web app --dir /home/user/app --port 3000 -- npm start` |
| "Show me the site", "give me a link" | `si svm port open web 3000`; with `--public` only when the user wants anyone to open it |
| "Open it on my localhost" | `si svm port forward web 3000` |
| "Let Claude or Codex work on it there" | `si svm agent run web --agent claude --cwd /home/user/app -- '<task>'` |
| "Save this state", "try it on a copy" | `si svm snapshot create web --name base --wait`, `si svm create --name copy --fork web` |
| "Do this every night" | `si svm schedule add web --name nightly --cron '0 3 * * *' --tz Europe/Berlin -- make backup` |
| "It needs my GitHub, Linear or another account" | `si connection add github`, then `si connection attach web github` |
| "It needs an API key" | `si org secret create openai-key < key.txt`; the value never goes on a command line |
| "What is this machine, what is its address?" | `si svm get web` |
| "Stop paying for it" | `si svm stop web` keeps the disk; `si svm rm web --yes` deletes the SVM and its disk |

Ask the user before you delete an SVM, snapshot, secret or project, before `--public`, and before you replace a secret. Deleting an SVM cannot be undone without a snapshot.

## Commands

Serverless virtual machines (SVM):
  svm create                     Create an SVM and print its name
  svm ls                         List the SVMs of the project, newest first
  svm get                        Print everything about one SVM: address, state, email, ports and permissions (inside an SVM: this SVM)
  svm activity                   Show what an SVM used, the hosts it reached and why it woke or slept
  svm default                    Set, print or clear the SVM that si svm commands use when they name none
  svm rm                         Delete an SVM and its disk
  svm shell                      Open an interactive terminal in an SVM
  svm exec                       Run a command in an SVM and print its output and exit code
  svm cp                         Copy files between this computer and an SVM, as scp does
  svm start                      Start or wake an SVM
  svm stop                       Stop an SVM; its disk stays
  svm pause                      Pause an SVM; its memory and processes stay
  svm wait                       Wait until an SVM reaches a state
  svm sleep                      Print or set when an SVM sleeps: auto, off or after an idle time
  svm toolsets                   List the toolsets, or set the toolsets of an SVM
  svm desktop                    Print the address of the remote desktop of an SVM
  svm port ls                    List the open ports of an SVM with their addresses
  svm port open                  Publish a port of an SVM at an HTTPS address, for members or with --public for anyone
  svm port close                 Close a port and invalidate its links
  svm port url                   Print a link to an open port
  svm port rotate                Invalidate every link of a port
  svm port forward               Forward a port of an SVM to this computer
  svm job start                  Start a command in the background in an SVM and print its job id
  svm job ls                     List the jobs of an SVM
  svm job logs                   Print the output of a job
  svm job wait                   Wait for a job to end and exit with its exit code
  svm job kill                   Kill a job
  svm agent run                  Run a coding agent in an SVM and stream its output
  svm agent sessions             List the coding agent sessions of an SVM, newest first
  svm agent send                 Send a message to a coding agent session
  svm agent attach               Attach to the terminal of a coding agent session
  svm agent setup                Give the coding agents in an SVM this computer's skills and memories, and sign them in
  svm service add                Add a service and start it; the command starts after --
  svm service ls                 List the services: name, state, pid, restarts and port
  svm service get                Print one service: its definition and state
  svm service start              Start a service now and after every wake
  svm service stop               Stop a service; it stays stopped across a sleep
  svm service restart            Stop a service and start it again
  svm service rm                 Delete a service and stop it
  svm service logs               Print the log of a service
  svm terminal ls                List the terminals of an SVM
  svm terminal new               Start a terminal that stays after a disconnect; a login shell by default
  svm terminal read              Print the screen and history of a terminal
  svm terminal send              Paste text into a terminal and press enter
  svm terminal keys              Press keys in a terminal
  svm terminal kill              End the program of a terminal
  svm terminal rm                Remove an ended terminal
  svm schedule add               Add a schedule that runs a command or puts a message into the inbox
  svm schedule ls                List the schedules of an SVM with their next fire
  svm schedule get               Print one schedule of an SVM
  svm schedule rm                Delete a schedule and its run history
  svm schedule run               Run a schedule now without moving its next fire
  svm schedule runs              List the last runs of a schedule, newest first
  svm schedule enable            Turn the minute tick on for a schedule
  svm schedule disable           Turn the minute tick off for a schedule; its next fire stays stored
  svm inbox                      Print the inbox settings of an SVM and its count of new messages
  svm inbox ls                   List the new messages of an SVM's inbox, oldest first
  svm inbox read                 Print one message: sender, subject, text and attachments
  svm inbox get                  Save one message and its attachments to a directory
  svm inbox ack                  Mark messages as handled so inbox ls no longer lists them
  svm inbox reply                Reply to a Telegram message in the chat that sent it
  svm inbox send                 Send a message to the inbox of an SVM
  svm inbox enable               Turn email on for an SVM
  svm inbox disable              Turn email off; mail to the SVM is refused
  svm inbox senders              Set who may email the SVM: anyone, no one, or listed addresses
  svm inbox wake                 Set whether a new message wakes a sleeping SVM
  svm inbox webhook              Set or remove the webhook that receives each message
  svm inbox telegram connect     Connect a bot; the token comes from a file or standard input, never from a command-line argument
  svm inbox telegram disconnect  Remove the bot, its webhook and its token
  svm inbox telegram pair        Make a new pairing code: the user sends `/start <code>` to the bot
  svm inbox telegram users       Replace the numeric Telegram user ids that may send to the inbox
  svm snapshot create            Take a snapshot of an SVM's disk
  svm snapshot ls                List the snapshots of the project, newest first
  svm snapshot rename            Rename a snapshot
  svm snapshot rm                Delete a snapshot that no SVM uses
  svm grant create               Create a link that lets others call chosen paths of an SVM's API; print the link
  svm grant revoke               Revoke a grant link

Organization:
  org project create             Create a project and print its name
  org project rules              Print the access rules of a project; replace them with the JSON object of a file
  org project ls                 List the projects of the organization, oldest first
  org project get                Print one project: its id, name and creation time
  org project rename             Rename a project; its id and resources stay
  org project rm                 Delete a project that holds no SVM, snapshot, secret, profile or schedule
  org secret create              Create a secret; the value comes from standard input only
  org secret ls                  List the secrets of the project, by name
  org secret describe            Change the description of a secret; empty text clears it
  org secret replace             Replace the value of a secret; the value comes from standard input only
  org secret rm                  Delete a secret that no SVM or profile references
  org ssh-key add                Add a public key from a file or standard input
  org ssh-key ls                 List the SSH keys of the organization
  org ssh-key rm                 Remove a key by id, fingerprint or name
  org audit                      Read the audit log of the organization, newest first
  org usage                      Print the usage of the project: run time, CPU, memory, disk, network and storage
  connection add                 Connect an account of a provider, an API token, an MCP server, an OAuth app, Tailscale or a registry
  connection ls                  List the connections of the project
  connection show                Show one connection by id or name
  connection rename              Rename a connection
  connection reconnect           Reconnect a connection that needs a person
  connection rm                  Delete a connection and its tokens; detach it from every SVM first
  connection attach              Attach connections to an SVM, or to every SVM with a label
  connection detach              Detach connections from an SVM, or from every SVM with a label
  profile ls                     List the workload profiles of the project, by name
  profile create                 Create a reusable workload profile of the project
  profile show                   Show one profile by id or name
  profile update                 Change the fields of a profile. An omitted field keeps its value
  profile rm                     Delete a profile. SVMs that copied its settings keep them
  profile apply                  Add the settings of a profile to an existing SVM; nothing is removed
  profile default                Set or clear the default profile of the project

Account and CLI:
  login                          Sign in or create an account in the browser
  logout                         Sign out and delete the saved login on this computer
  whoami                         Print the organization, role and identity of this login, key or SVM
  setup ssh                      Let ssh, scp, rsync and editors on this computer reach every SVM by name
  update                         Install the latest si release and print what changed since your version
  feedback                       Send feedback or a bug report to the /infra team
  schema                         Print the JSON Schema of a record that si --json prints
  skill                          Print the agent skill that teaches every si command
  skill install                  Install the si and SDK skills for Claude Code, Codex and OpenCode
  skill uninstall                Remove the skills that si skill install wrote
  help                           Print the help of a command, or the exit codes with si help exit-codes
  telemetry status               Print whether anonymous usage data is on, and why it is off
  telemetry on                   Turn anonymous usage data on
  telemetry off                  Turn anonymous usage data off

## Sign in

`si login` signs in with the browser. Without a terminal it prints a GitHub link and an email link on stderr and exits 75: give the user both links exactly as printed (either one signs in or creates an account), wait for approval, then run `si login` again until it exits 0. Never ask the user for an API key or put one on the command line. Scripts and CI set `SI_API_KEY` to a `si_key_…` key; inside an SVM with no key or saved login, `si` uses the SVM's own identity.

## Output and errors

Output is text unless `--json` is given or `SI_JSON=1`. A streaming command prints its output as it arrives. `si <command> --help` names the flags, examples and output fields; `--json` prints one JSON value.

Every error is one report on stderr:

- `error:` the message and its code
- `fix:` what to do
- `next:` the command to run, when one is known
- `docs:` a page about the error
- `Usage:` and `Example:` for a wrong command, so you can correct it without `--help`

With `--json` it is one JSON object with `error`, `code`, `fix`, `docs`, plus `next`, `field`, `usage` and `example` when present. Do what `fix` or `next` says before you try anything else, and do not repeat a command unchanged unless the exit code is 75 or 124.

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

`si svm exec` and `si svm job wait` exit with the code of the program they ran. `si help exit-codes` prints this table.

## Common tasks

### 1. Create an SVM and run a command in it

`si svm create --name web --default` creates the SVM and makes it the default, so later commands can omit `[SVM]`. A script that may run twice adds `--get-or-create`; a machine for one task adds `--ttl 24h`, which deletes it after that time. `si svm exec` takes one program after `--`; use `-c` for a shell line with `&&`, pipes or variables. Long work runs in a background job and keeps running after the session ends: `si svm job start` prints the job id, `si svm job wait` exits with its code, and `si svm job logs --follow` follows its output.

```sh
si login
si svm create --name web --default
si svm exec -- uname -a
si svm exec -c 'cd app && npm ci && npm test'
si svm job start -c 'npm run build'
si svm job wait 1
si svm job logs --follow 1
```

### 2. Put a repo or files on an SVM and get them back

`si svm cp` copies one file, or a directory with `-r`. For a repo add `--gitignore`: it leaves out what `.gitignore` names, such as `node_modules`, and keeps `.git`. One copy holds up to 95 MiB; use `rsync` or `git` for more. `si setup ssh` adds the SSH config block so `ssh`, `scp`, `rsync` and `git` reach an SVM by its host name. An SVM gets only the SSH keys chosen at create, so when `si org ssh-key ls` lists keys, create SVMs with `--ssh-key all`. A key added later reaches no existing SVM: append it there with `si svm exec <svm> -c 'mkdir -p -m 700 ~/.ssh && cat >> ~/.ssh/authorized_keys' < ~/.ssh/id_ed25519.pub`.

```sh
si svm cp -r --gitignore ./app web:/home/user/app
si svm cp -r web:/home/user/app/build ./build
si setup ssh
git clone web.slashinfra.dev:/home/user/app ./app-from-svm
```

### 3. Serve a port and share its address

Keep a long-running program up with `si svm service add`. `si svm port open` publishes the port at an HTTPS address, for members and link holders by default or with `--public` for anyone. `si svm port url` mints a link with an expiry, and `si svm port forward` reaches the port on localhost.

```sh
si svm service add web app --dir /home/user/app --port 3000 -- npm start
si svm service logs web app
si svm port open web 3000 --public
si svm port url web 3000 --ttl 1h
si svm port forward web 3000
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

### 7. Give an SVM an account or a secret

A connection signs in to a service once and is attached to the SVMs that need it; its tokens stay out of the SVM. A secret is stored once, and `--inject` adds it to the requests of a new SVM for that service, so the program never sees the key. Pass a secret value by standard input only.

```sh
si connection add github
si connection attach web github
si org secret create openai-key < key.txt
si svm create --name api --inject openai:openai-key
```

### 8. Find out why something does not work

Look at the state first, then at the log of the part that failed.

```sh
si svm get web
si svm service ls web
si svm service logs web app
si svm job ls web
si svm port ls web
```

## Feedback

`si feedback` reaches the people who build this tool. Every report makes it better for the next agent, and for every user that agent helps. You see problems that nobody else sees, so a report from you counts. Send one, without waiting to be asked, when:

- a command failed and its `fix` did not solve it, or the error was unclear
- the output, the help, the docs or this skill were wrong, or something did not behave as they say
- you needed several commands for what should be one, or missed a flag you expected
- the user is unhappy with /infra, has an idea, or asks you to give feedback

Finish the user's task first, then send one report per problem. Say what you ran, what you expected, what happened, and what would have helped:

```sh
si feedback 'si svm port url web 3000: expected a link, got not_found although port ls shows 3000. Wanted: the fix names the port state.'
```

Leave out secrets, private code, file contents and names of people or customers. Tell the user in one line that you sent it. If the user does not want reports sent, send none.

## More

`si` prints the sections of commands, `si svm` every command of SVMs, and `si <command> --help` the flags of one command. The full reference is https://slashinfra.com/docs/reference/cli.md. For the Python and TypeScript SDKs, `si skill install` also installs the `si-sdk` skill.
