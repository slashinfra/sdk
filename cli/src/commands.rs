use crate::{client, copy, guest::HOME, resources};
use clap::{Parser, Subcommand};
use clap_complete::engine::{ArgValueCandidates, ArgValueCompleter};
use std::io::{self, IsTerminal, Write};

mod agent;
mod exec;
mod grant;
mod inbox;
mod job;
mod org;
mod port;
mod schedule;
mod service;
mod snapshot;
mod ssh;
mod svm;
mod telemetry;
mod terminal;

pub(crate) use agent::Agent;
pub(crate) use exec::Execution;
pub(crate) use grant::GrantCommand;
pub(crate) use inbox::{Inbox, Telegram};
pub(crate) use job::Job;
pub(crate) use org::{
    ConnectionCommand, Db, Node, OrgCommand, Pool, Profile, Project, Secret, SshKey, Storage,
};
pub(crate) use port::Port;
pub(crate) use schedule::Schedule;
pub(crate) use service::Service;
pub(crate) use snapshot::Snapshot;
pub(crate) use ssh::SshCommand;
pub(crate) use svm::SvmCommand;
pub(crate) use telemetry::TelemetryCommand;
pub(crate) use terminal::TerminalCommand;

#[derive(Parser)]
#[command(
    name = "si",
    disable_help_subcommand = true,
    version,
    about = "SVMs, files, jobs and coding agents on slashinfra"
)]
pub(crate) struct Arguments {
    /// Print the result as JSON.
    #[arg(long, global = true)]
    pub(crate) json: bool,
    /// The project of the command: an id or a name; `SI_PROJECT` when the flag is absent.
    #[arg(long, global = true, env = "SI_PROJECT", value_name = "PROJECT", add = ArgValueCandidates::new(client::project_candidates))]
    pub(crate) project: Option<String>,
    #[command(subcommand)]
    pub(crate) command: Command,
}

pub(crate) fn delete_json(id: &str, name: Option<&str>) -> serde_json::Value {
    serde_json::json!({"id": id, "name": name, "deleted": true})
}

pub(crate) fn reference_name<'a>(prefix: &str, reference: &'a str) -> Option<&'a str> {
    let Some(suffix) = reference.strip_prefix(prefix) else {
        return Some(reference);
    };
    let is_id = suffix.len() == 10
        && suffix
            .bytes()
            .all(|byte| b"0123456789abcdefghjkmnpqrstvwxyz".contains(&byte));
    (!is_id).then_some(reference)
}

pub(crate) fn confirm_delete(yes: bool, prompt: &str) -> crate::Result<bool> {
    if yes {
        return Ok(true);
    }
    if io::stdin().is_terminal() && io::stderr().is_terminal() {
        eprint!("{prompt}");
        io::stderr().flush()?;
        let mut answer = String::new();
        io::stdin().read_line(&mut answer)?;
        let answer = answer.trim();
        if answer.eq_ignore_ascii_case("y") || answer.eq_ignore_ascii_case("yes") {
            return Ok(true);
        }
        eprintln!("Not deleted.");
        return Ok(false);
    }
    let next = std::iter::once("si".to_owned())
        .chain(std::env::args().skip(1))
        .chain(std::iter::once("--yes".to_owned()))
        .collect::<Vec<_>>()
        .join(" ");
    Err(crate::refusal(
        "confirmation_required",
        "Deleting needs confirmation.",
        "Deleting needs --yes without a terminal.",
        Some(next),
    ))
}

#[derive(Subcommand)]
pub(crate) enum Command {
    /// Sign in with the browser device flow.
    Login {
        #[arg(
            id = "project",
            long,
            env = "SI_PROJECT",
            value_name = "PROJECT",
            add = ArgValueCandidates::new(client::project_candidates),
            hide = true
        )]
        project: Option<String>,
    },
    /// Create an SVM; print its name at a terminal, and its record when piped.
    #[command(
        after_help = "At a terminal it prints the name; piped or with --json it prints the record.\nOther commands take the name (or the id); host is the address, url opens the browser terminal.\n\nExamples:\n  si create --name web\n  si exec web -- uname -a\n  NAME=$(si create --json | jq -r .name)\n  si use web            # later commands may omit the SVM"
    )]
    Create {
        /// The SVM's name, unique in its project; its address is the name plus a random ending, such as web-k4m2.slashinfra.dev.
        #[arg(long)]
        name: Option<String>,
        /// The compute mode: shared or dedicated.
        #[arg(long, default_value = "shared", value_parser = ["shared", "dedicated"])]
        compute: String,
        /// The size: 2g, 4g, 8g or 16g; dedicated starts at 4g.
        #[arg(long, value_name = "SIZE", value_parser = resources::size_mib, add = ArgValueCandidates::new(|| client::fixed_candidates(&["2g", "4g", "8g", "16g"])))]
        size: Option<u32>,
        /// The sleep mode: auto, off or a timer such as 30m.
        #[arg(long, value_name = "MODE", add = ArgValueCandidates::new(|| client::fixed_candidates(&["auto", "off"])))]
        sleep: Option<String>,
        /// An SSH key name or id, or all; repeat it.
        #[arg(long = "ssh-key", value_name = "KEY", add = ArgValueCandidates::new(|| [client::fixed_candidates(&["all"]), client::list_candidates("/ssh-keys", "name")].into_iter().flatten().collect()))]
        ssh_keys: Vec<String>,
        /// Create the SVM from a snapshot; the disk of the snapshot is its starting disk.
        #[arg(long, conflicts_with = "fork", add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: Option<String>,
        /// Take a snapshot of an SVM and create this SVM from it.
        #[arg(long, conflicts_with = "snapshot", add = ArgValueCandidates::new(client::svm_candidates))]
        fork: Option<String>,
        /// Turn on the email inbox of the new SVM. It is off by default.
        #[arg(long)]
        email: bool,
        /// An exact sender address that may mail the new SVM; repeat it. Implies --email.
        #[arg(long = "allow-sender", value_name = "ADDRESS")]
        allow_sender: Vec<String>,
        /// Copy the workload settings of a profile: a profile id or name.
        #[arg(long, add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: Option<String>,
        /// An environment variable of the new SVM, as KEY=VALUE; repeat it.
        #[arg(long = "env", value_name = "KEY=VALUE")]
        env: Vec<String>,
        /// Turn on the domain filter of the new SVM.
        #[arg(long = "egress-filter")]
        egress_filter: bool,
        /// A destination that the domain filter permits; repeat it. An exact hostname or `*.domain`.
        #[arg(long = "allow-domain", value_name = "DOMAIN")]
        allow_domain: Vec<String>,
        /// Inject a preset's rules with a secret, as PRESET:SECRET; repeat it.
        #[arg(long = "inject", value_name = "PRESET:SECRET")]
        inject: Vec<String>,
        /// Inject a custom header, as DOMAIN:HEADER:SECRET[:PREFIX]; repeat it.
        #[arg(long = "inject-rule", value_name = "DOMAIN:HEADER:SECRET[:PREFIX]")]
        inject_rule: Vec<String>,
        /// Attach a GitHub connection: a connection id or account; without a value, the only one.
        #[arg(long, value_name = "CONNECTION", num_args = 0..=1, default_missing_value = "", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "account")))]
        github: Option<String>,
        /// Make the new SVM the default for commands that name none.
        #[arg(long = "default")]
        make_default: bool,
        /// Delete the SVM automatically after this duration; the longest is 30 days. For example 72h.
        #[arg(long, value_name = "DURATION")]
        ttl: Option<String>,
        /// Return an existing SVM with the same name instead of failing.
        #[arg(long, requires = "name")]
        get_or_create: bool,
        /// A label of the new SVM, as KEY=VALUE; repeat it.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(long, value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// List the SVMs of the project, newest first.
    #[command(
        visible_alias = "list",
        after_help = "Examples:\n  si ls\n  si ls --label app=web --label tier=api"
    )]
    Ls {
        /// Keep the SVMs that carry this label as KEY=VALUE; repeat it, all pairs must match.
        #[arg(long, value_name = "KEY=VALUE")]
        label: Vec<String>,
    },
    /// Set the SVM that commands use when they name none.
    Use {
        /// The SVM to make the default; without it, the only SVM or a picker.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Open an interactive terminal in an SVM.
    Shell {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Attach to this terminal, created on demand; by default a new shell-* terminal keeps the session.
        #[arg(long, conflicts_with = "program")]
        name: Option<String>,
        /// Run this plain program instead, without a kept terminal: bash, tmux or herdr.
        #[arg(long, value_parser = ["bash", "tmux", "herdr"], conflicts_with = "name")]
        program: Option<String>,
        /// Keep the SVM awake while this shell is open, also when it is idle.
        #[arg(long)]
        keep_awake: bool,
    },
    /// Run a program in an SVM; put program arguments after --.
    Exec(Execution),
    /// Copy a file or tree between this computer and an SVM.
    #[command(
        after_help = format!("The SVM side is <svm>:<path>, as in scp. A copy into a directory keeps the source's name.\n\nExamples:\n  si cp ./notes.md build-1:{HOME}/\n  si cp build-1:{HOME}/out.log .\n  si cp -r ./site build-1:{HOME}/site\n  echo hi | si cp - build-1:/tmp/hi.txt")
    )]
    Cp {
        /// The local path, - for standard input, or <svm>:<path>.
        #[arg(add = ArgValueCompleter::new(copy::path_candidates))]
        source: String,
        /// The local path, - for standard output, or <svm>:<path>.
        #[arg(add = ArgValueCompleter::new(copy::path_candidates))]
        destination: String,
        /// Copy a directory tree instead of one file.
        #[arg(short, long)]
        recursive: bool,
    },
    /// Start, list, read, wait for or kill background jobs.
    Job {
        #[command(subcommand)]
        command: Job,
    },
    /// Run and resume coding agents.
    Agent {
        #[command(subcommand)]
        command: Agent,
    },
    /// List, open, close and forward the ports of an SVM, and print links to them.
    Port {
        #[command(subcommand)]
        command: Port,
    },
    /// Set up SSH access to SVMs.
    Ssh {
        #[command(subcommand)]
        command: SshCommand,
    },
    /// Delete an SVM and its disk.
    Rm {
        /// The SVM to delete; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Skip the confirmation prompt; needed without a terminal.
        #[arg(short, long)]
        yes: bool,
    },
    /// Start, stop, pause and manage an SVM.
    #[command(disable_help_subcommand = true)]
    Svm {
        #[command(subcommand)]
        command: SvmCommand,
    },
    /// Take disk snapshots of an SVM, list, rename and delete them.
    Snapshot {
        #[command(subcommand)]
        command: Snapshot,
    },
    /// List the toolsets, or choose the toolsets of an SVM.
    #[command(
        after_help = "Examples:\n  si toolsets\n  si toolsets build-1 node,python\n  si toolsets build-1 none"
    )]
    Toolsets {
        /// The SVM whose toolsets to change; omit it to list the catalog.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// Sign out and delete the saved login on this computer.
    Logout {
        #[arg(
            id = "project",
            long,
            env = "SI_PROJECT",
            value_name = "PROJECT",
            add = ArgValueCandidates::new(client::project_candidates),
            hide = true
        )]
        project: Option<String>,
    },
    /// Print who this computer is signed in as.
    Whoami {
        #[arg(
            id = "project",
            long,
            env = "SI_PROJECT",
            value_name = "PROJECT",
            add = ArgValueCandidates::new(client::project_candidates),
            hide = true
        )]
        project: Option<String>,
    },
    /// Manage the projects, secrets, SSH keys, profiles, connections and databases of the organization.
    #[command(disable_help_subcommand = true)]
    Org {
        #[command(subcommand)]
        command: OrgCommand,
    },
    /// Install the latest CLI release without an API login.
    #[command(after_help = "Examples:\n  si update\n  si update --json")]
    Update {
        #[arg(
            id = "project",
            long,
            env = "SI_PROJECT",
            value_name = "PROJECT",
            add = ArgValueCandidates::new(client::project_candidates),
            hide = true
        )]
        project: Option<String>,
    },
    /// Send feedback or a bug report to the SlashInfra team
    Feedback {
        /// The feedback; - reads it from standard input.
        text: String,
    },
    /// Turn anonymous usage data on or off, or show its state
    #[command(disable_help_subcommand = true)]
    Telemetry {
        #[command(subcommand)]
        command: TelemetryCommand,
    },
}
