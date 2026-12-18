//! si, the SlashInfra command-line client: the entry points and the dispatch to one module per command group.

use clap::{CommandFactory, FromArgMatches};
use commands::{Agent, Arguments, Command, Job, OrgCommand, Port};
use serde_json::json;
use std::{
    io::{self, IsTerminal, Read, Write},
    process::ExitCode,
    time::Instant,
};

mod agents;
mod audit;
mod auth;
mod background;
mod client;
mod commands;
mod completion;
mod config;
mod connections;
mod copy;
mod databases;
mod docs;
mod environment;
mod exec;
mod feedback;
mod forward;
mod grants;
mod guest;
mod help;
mod inbox;
mod job;
mod json;
mod nodes;
mod notice;
mod oauth;
mod pools;
mod ports;
mod profiles;
mod projects;
mod resources;
mod schedule;
mod secrets;
mod snapshots;
mod ssh;
mod ssh_keys;
mod state;
mod storage;
mod svc;
mod svm;
mod telemetry;
mod terminal;
mod timing;
mod update;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

/// Commands whose standard output is a program, a log or an attached terminal, never a result.
fn streams_output(command: &Command) -> bool {
    match command {
        Command::Exec(_) | Command::Shell { .. } | Command::Cp { .. } | Command::Update { .. } => {
            true
        }
        Command::Job { command } => matches!(command, Job::Logs { .. } | Job::Start(_)),
        Command::Agent { command } => matches!(
            command,
            Agent::Run { .. } | Agent::Send { .. } | Agent::Attach { .. }
        ),
        Command::Port { command } => matches!(command, Port::Forward { .. }),
        Command::Login { .. }
        | Command::Logout { .. }
        | Command::Whoami { .. }
        | Command::Create { .. }
        | Command::Ls { .. }
        | Command::Use { .. }
        | Command::Ssh { .. }
        | Command::Rm { .. }
        | Command::Svm { .. }
        | Command::Snapshot { .. }
        | Command::Toolsets { .. }
        | Command::Org { .. }
        | Command::Feedback { .. }
        | Command::Telemetry { .. } => false,
    }
}

/// The clap names of the subcommands that were matched, such as `svm create`: names only, never an argument value.
fn command_path(matches: &clap::ArgMatches) -> String {
    let mut path = Vec::new();
    let mut current = matches;
    while let Some((name, child)) = current.subcommand() {
        path.push(name);
        current = child;
    }
    path.join(" ")
}

/// Whether this command sends a telemetry event: telemetry and feedback are explicit actions, not usage to measure.
fn sends_telemetry(path: &str) -> bool {
    path != "feedback" && path != "telemetry" && !path.starts_with("telemetry ")
}

/// The top-level command that the words name, when they name one: the docs page of a usage error.
fn top_level_command(values: &[String]) -> Option<String> {
    let mut index = 0;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            value => {
                return Arguments::command()
                    .get_subcommands()
                    .any(|child| child.get_name() == value)
                    .then(|| value.to_owned());
            }
        }
    }
    None
}

fn main() -> ExitCode {
    timing::start();
    let code = run();
    timing::emit_exit(code);
    ExitCode::from(code)
}

fn run() -> u8 {
    let started = Instant::now();
    completion::complete();
    let values: Vec<String> = std::env::args().skip(1).collect();
    if values
        .iter()
        .any(|value| value == "--version" || value == "-V")
        && values
            .iter()
            .all(|value| ["--json", "--version", "-V"].contains(&value.as_str()))
    {
        println!("{}", env!("CARGO_PKG_VERSION"));
        return 0;
    }
    if values == ["--build-info"] {
        println!(
            "{}",
            json!({"version":env!("CARGO_PKG_VERSION"),"source_commit":env!("SI_SOURCE_SHA"),"target":env!("SI_TARGET")})
        );
        return 0;
    }
    if values == ["--identity"] {
        println!("slashinfra-cli-v1");
        return 0;
    }
    if values == ["--background"] {
        if let Err(error) = background::run() {
            eprintln!("{error}");
        }
        return 0;
    }
    if values == ["--cli-schema"] {
        let mut command = Arguments::command();
        command.build();
        let schema = help::command_schema(&command, "");
        if let Err(error) = writeln!(io::stdout(), "{schema}")
            && error.kind() != io::ErrorKind::BrokenPipe
        {
            eprintln!("{error}");
            return 1;
        }
        return 0;
    }
    if help::requests_top_level_help(&values) {
        if let Err(error) = help::print_top_level_help(Arguments::command()) {
            eprintln!("{error}");
            return 1;
        }
        return 0;
    }
    let matches = match Arguments::command().try_get_matches_from(std::env::args_os()) {
        Ok(matches) => matches,
        Err(error) => {
            if !error.use_stderr() {
                if let Err(failure) = error.print() {
                    eprintln!("{failure}");
                    return 1;
                }
                return 0;
            }
            let page = docs::cli_page(top_level_command(&values).as_deref());
            if values.iter().any(|value| value == "--json") {
                eprintln!(
                    "{}",
                    json!({"error": error.to_string(), "code": null, "fix": null, "docs": page})
                );
                return 2;
            }
            if let Err(failure) = error.print() {
                eprintln!("{failure}");
                return 1;
            }
            eprintln!("  docs: {page}");
            return 2;
        }
    };
    let mut arguments = match Arguments::from_arg_matches(&matches) {
        Ok(arguments) => arguments,
        Err(error) => {
            if let Err(failure) = error.print() {
                eprintln!("{failure}");
            }
            return 2;
        }
    };
    let command = command_path(&matches);
    // A pipe is a program or a script: JSON is the stable answer there unless the command writes a stream. The auth commands print
    // their own text unless `--json` is given, so a captured `si login` stays in agent mode and prints the handoff to stderr.
    let explicit_text = matches!(
        arguments.command,
        Command::Login { .. } | Command::Logout { .. } | Command::Whoami { .. }
    );
    if !arguments.json
        && !explicit_text
        && !io::stdout().is_terminal()
        && !streams_output(&arguments.command)
    {
        arguments.json = true;
    }
    let telemetry = telemetry::state().ok();
    let notice = sends_telemetry(&command)
        && telemetry
            .as_ref()
            .is_some_and(|state| state.enabled && state.notice)
        && io::stderr().is_terminal();
    if notice {
        // The notice is best effort: failing to record it must not change what the command prints or returns.
        if telemetry::show_notice().is_err() {}
    }
    let updates = !matches!(&arguments.command, Command::Update { .. });
    let refresh_latest = updates
        && match notice::needs_refresh() {
            Ok(refresh) => refresh,
            Err(error) => {
                eprintln!("{error}");
                false
            }
        };
    let result = match &arguments.command {
        Command::Login { .. } | Command::Logout { .. } | Command::Whoami { .. } => {
            auth::run(&arguments)
        }
        Command::Update { .. } => update::run(arguments.json),
        Command::Create { .. } | Command::Ls { .. } | Command::Rm { .. } => svm::svms(&arguments),
        Command::Ssh { command } => ssh::run(command, arguments.json),
        Command::Use { svm } => {
            svm::use_svm(svm.as_deref(), arguments.json, arguments.project.as_deref())
        }
        Command::Toolsets {
            svm,
            toolsets: names,
        } => svm::toolsets(
            svm.as_deref(),
            names.as_deref(),
            arguments.json,
            arguments.project.as_deref(),
        ),
        Command::Shell {
            svm,
            name,
            program,
            keep_awake,
        } => match program {
            Some(program) => terminal::open(
                svm.as_deref(),
                program,
                &[],
                arguments.project.as_deref(),
                *keep_awake,
            ),
            None => terminal::shell(
                svm.as_deref(),
                name.as_deref(),
                *keep_awake,
                arguments.project.as_deref(),
            ),
        },
        Command::Exec(execution) => exec::run(execution, arguments.project.as_deref()),
        Command::Cp {
            source,
            destination,
            recursive,
        } => copy::run(
            source,
            destination,
            *recursive,
            arguments.project.as_deref(),
        ),
        Command::Job { command } => job::run(command, arguments.json, arguments.project.as_deref()),
        Command::Agent { command } => {
            agents::run(command, arguments.json, arguments.project.as_deref())
        }
        Command::Port { command } => {
            ports::run(command, arguments.json, arguments.project.as_deref())
        }
        Command::Svm { command } => svm::run(command, arguments.json, arguments.project.as_deref()),
        Command::Snapshot { command } => {
            snapshots::run(command, arguments.json, arguments.project.as_deref())
        }
        Command::Org { command } => org(command, arguments.json, arguments.project.as_deref()),
        Command::Feedback { text } => feedback::run(text, arguments.json),
        Command::Telemetry { command } => telemetry::run(command, arguments.json),
    };
    let (code, error_code) = match result {
        Ok(code) => (code, None),
        Err(error) => {
            let api = error.downcast_ref::<auth::ApiError>();
            let failure = error.downcast_ref::<Failure>();
            let error_code = api
                .and_then(auth::ApiError::code)
                .map(String::from)
                .or_else(|| failure.and_then(|failure| failure.error_code.clone()));
            if arguments.json {
                match (api, failure) {
                    (Some(api), _) => eprintln!("{}", api.body()),
                    (None, Some(failure)) if !failure.fix.is_empty() => eprintln!(
                        "{}",
                        json!({"error": failure.message, "code": error_code, "fix": failure.fix, "next": failure.next})
                    ),
                    _ => eprintln!(
                        "{}",
                        json!({"error": error.to_string(), "code": error_code, "fix": null})
                    ),
                }
            } else if let Some(failure) = failure.filter(|failure| !failure.fix.is_empty()) {
                eprintln!("error: {error}\n  fix: {}", failure.fix);
                if let Some(next) = &failure.next {
                    eprintln!("  next: {next}");
                }
            } else if api.is_some() || error.is::<copy::LocalError>() {
                eprintln!("error: {error}");
            } else {
                eprintln!("{error}");
            }
            (auth::exit_code(error.as_ref()), error_code)
        }
    };
    if updates && let Err(error) = notice::finish(arguments.json) {
        eprintln!("{error}");
    }
    let telemetry = if !notice
        && let Some(state) = &telemetry
        && sends_telemetry(&command)
    {
        telemetry::event(state, &command, code, error_code.as_deref(), started)
    } else {
        None
    };
    let job = match (refresh_latest, telemetry) {
        (false, None) => None,
        (true, None) => Some(background::Job::RefreshLatest),
        (false, Some(event)) => Some(background::Job::Telemetry { event }),
        (true, Some(event)) => Some(background::Job::RefreshLatestAndTelemetry { event }),
    };
    if let Some(job) = &job {
        background::spawn_background(job);
    }
    code
}

/// The org commands and the module that runs each group.
fn org(command: &OrgCommand, json_output: bool, project: Option<&str>) -> Result<u8> {
    match command {
        OrgCommand::Project { command } => projects::run(command, json_output),
        OrgCommand::Secret { command } => secrets::run(command, json_output, project),
        OrgCommand::SshKey { command } => ssh_keys::run(command, json_output),
        OrgCommand::Profile { command } => profiles::run(command, json_output, project),
        OrgCommand::Connection { command } => connections::run(command, json_output),
        OrgCommand::Db { command } => databases::run(command, json_output, project),
        OrgCommand::Audit {
            action,
            actor,
            from,
            to,
        } => audit::run(
            action.as_deref(),
            actor.as_deref(),
            from.as_deref(),
            to.as_deref(),
            json_output,
        ),
        OrgCommand::Storage { command } => storage::run(command, json_output),
        OrgCommand::Pool { command } => pools::run(command, json_output),
        OrgCommand::Node { command } => nodes::run(command, json_output),
    }
}

#[derive(Debug)]
struct Failure {
    message: String,
    code: u8,
    error_code: Option<String>,
    fix: String,
    next: Option<String>,
}
impl std::fmt::Display for Failure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.message)
    }
}
impl std::error::Error for Failure {}
fn usage(message: impl Into<String>) -> Box<dyn std::error::Error> {
    failure(message, 2, None)
}

fn failure(
    message: impl Into<String>,
    code: u8,
    error_code: Option<&str>,
) -> Box<dyn std::error::Error> {
    Box::new(Failure {
        message: message.into(),
        code,
        error_code: error_code.map(String::from),
        fix: String::new(),
        next: None,
    })
}

/// A refusal of the CLI itself: a usage error (exit 2) with its catalog code, the fix and, when known, the corrected command.
#[allow(dead_code, reason = "W1 and W3 build their usage errors with it")]
pub(crate) fn refusal(
    code: &str,
    error: impl Into<String>,
    fix: impl Into<String>,
    next: Option<String>,
) -> Box<dyn std::error::Error> {
    Box::new(Failure {
        message: error.into(),
        code: 2,
        error_code: Some(code.to_owned()),
        fix: fix.into(),
        next,
    })
}

fn read_stdin() -> Result<String> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    Ok(text)
}
