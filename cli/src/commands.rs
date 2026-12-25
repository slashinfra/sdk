use crate::client;
use clap::{Parser, Subcommand};
use clap_complete::engine::ArgValueCandidates;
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
mod skill;
mod snapshot;
mod ssh;
mod svm;
mod telemetry;
mod terminal;

pub(crate) use agent::Agent;
pub(crate) use exec::Execution;
pub(crate) use grant::GrantCommand;
pub(crate) use inbox::{Inbox, MessageInput, Telegram};
pub(crate) use job::Job;
pub(crate) use org::{
    ConnectionCommand, Node, OrgCommand, Pool, Profile, Project, Secret, SshKey, Storage,
};
pub(crate) use port::Port;
pub(crate) use schedule::Schedule;
pub(crate) use service::Service;
pub(crate) use skill::{SkillCommand, SkillOptions};
pub(crate) use snapshot::Snapshot;
pub(crate) use ssh::SetupCommand;
pub(crate) use svm::SvmCommand;
pub(crate) use telemetry::TelemetryCommand;
pub(crate) use terminal::TerminalCommand;

#[derive(Parser)]
#[command(
    name = "si",
    disable_help_subcommand = true,
    version,
    about = "The /infra CLI"
)]
pub(crate) struct Arguments {
    /// Print the result as JSON.
    #[arg(long, global = true, env = "SI_JSON", value_parser = clap::builder::FalseyValueParser::new())]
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
    match reference.strip_prefix(prefix) {
        Some(suffix) if client::is_svm_id(suffix) => None,
        _ => Some(reference),
    }
}

pub(crate) fn quote(value: &str) -> String {
    format!("'{}'", value.replace('\'', "'\\''"))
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
    /// Sign in or create an account in the browser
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
    /// Print the organization, role and identity of this login, key or SVM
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
    /// Create SVMs and work in them: commands, files, ports, jobs, services, agents and their inbox
    #[command(disable_help_subcommand = true)]
    Svm {
        #[command(subcommand)]
        command: Box<SvmCommand>,
    },
    /// The projects, secrets, SSH keys, audit log and usage of the organization
    #[command(disable_help_subcommand = true)]
    Org {
        #[command(subcommand)]
        command: OrgCommand,
    },
    /// Connect provider accounts and attach them to SVMs
    #[command(disable_help_subcommand = true)]
    Connection {
        #[command(subcommand)]
        command: ConnectionCommand,
    },
    /// Create, apply and manage reusable workload profiles
    #[command(disable_help_subcommand = true)]
    Profile {
        #[command(subcommand)]
        command: Profile,
    },
    /// Configure tools on this computer for /infra
    #[command(disable_help_subcommand = true)]
    Setup {
        #[command(subcommand)]
        command: SetupCommand,
    },
    /// Install the latest si release and print what changed since your version
    #[command(after_help = "Examples:\n  si update\n  si update --check\n  si update --json")]
    Update {
        /// Print the notes of a newer release without installing it
        #[arg(long)]
        check: bool,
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
    /// Send feedback or a bug report to the /infra team
    Feedback {
        /// The feedback; - reads it from standard input.
        text: String,
    },
    /// Print the JSON Schema of a record that si --json prints
    Schema {
        /// The kebab-case schema name; omit it to list the schemas.
        name: Option<String>,
    },
    /// Print the agent skill that teaches every si command
    #[command(disable_help_subcommand = true)]
    Skill {
        // Stops the global --project from propagating into skill install and uninstall, which use --project as a scope flag.
        #[arg(long, value_name = "PROJECT", hide = true)]
        project: Option<String>,
        #[command(subcommand)]
        command: Option<SkillCommand>,
    },
    /// Print the help of a command, or the exit codes with si help exit-codes
    Help {
        /// The command, or exit-codes.
        topic: Vec<String>,
    },
    /// Turn anonymous usage data on or off, or show its state
    #[command(disable_help_subcommand = true)]
    Telemetry {
        #[command(subcommand)]
        command: TelemetryCommand,
    },
}
