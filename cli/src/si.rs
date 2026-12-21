//! si, the SlashInfra command-line client: the entry points and the dispatch to one module per command group.

use clap::{
    CommandFactory, FromArgMatches,
    error::{ContextKind, ContextValue, ErrorKind},
};
use commands::{Arguments, Command, OrgCommand};
use serde_json::json;
use std::{
    cell::RefCell,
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
mod docs;
mod environment;
mod exec;
mod feedback;
mod forward;
mod grants;
mod guest;
mod help;
mod images;
mod inbox;
mod job;
mod json;
mod nodes;
mod notice;
mod oauth;
mod outputs;
mod pools;
mod ports;
mod profiles;
mod projects;
mod resources;
mod schedule;
mod schema;
mod secrets;
mod service;
mod snapshots;
mod ssh;
mod ssh_keys;
mod state;
mod storage;
mod svm;
mod telemetry;
mod terminal;
mod timing;
mod update;
mod usage;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

thread_local! {
    static COMMAND_PATH: RefCell<String> = const { RefCell::new(String::new()) };
    static PROJECT_REF: RefCell<String> = const { RefCell::new(String::new()) };
    static SVM_REFERENCE: RefCell<String> = const { RefCell::new(String::new()) };
    static HOST_SUFFIX: RefCell<String> = const { RefCell::new(String::new()) };
}

fn set_command_path(path: &str) {
    COMMAND_PATH.with(|slot| path.clone_into(&mut slot.borrow_mut()));
}

fn current_command_path() -> String {
    COMMAND_PATH.with(|slot| slot.borrow().clone())
}

fn set_project_reference(project: Option<&str>) {
    PROJECT_REF.with(|slot| {
        let mut slot = slot.borrow_mut();
        slot.clear();
        if let Some(project) = project {
            slot.push_str(project);
        }
    });
}

fn set_svm_reference(reference: &str) {
    SVM_REFERENCE.with(|slot| {
        let mut slot = slot.borrow_mut();
        slot.clear();
        slot.push_str(reference);
    });
}

fn set_host_suffix(suffix: &str) {
    HOST_SUFFIX.with(|slot| {
        let mut slot = slot.borrow_mut();
        slot.clear();
        slot.push_str(suffix);
    });
}

fn current_project_reference() -> Option<String> {
    PROJECT_REF.with(|slot| {
        let value = slot.borrow();
        (!value.is_empty()).then(|| value.clone())
    })
}

fn current_svm_reference() -> Option<String> {
    SVM_REFERENCE.with(|slot| {
        let value = slot.borrow();
        (!value.is_empty()).then(|| value.clone())
    })
}

fn current_host_suffix() -> String {
    HOST_SUFFIX.with(|slot| {
        let value = slot.borrow();
        if value.is_empty() {
            format!(".{}", guest::HOST_ZONE)
        } else {
            value.clone()
        }
    })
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

/// The deepest clap command that the words name, with its path of canonical names.
fn clap_command(values: &[String]) -> (String, clap::Command) {
    let (path, command, _) = clap_command_position(values);
    (path, command)
}

/// The deepest clap command that the words name, with its path and the index of the first word that names no subcommand.
fn clap_command_position(values: &[String]) -> (String, clap::Command, Option<usize>) {
    let mut command = Arguments::command();
    command.build();
    let mut path = Vec::new();
    let mut index = 0;
    let mut unmatched = None;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            value if value.starts_with('-') => break,
            value => {
                let child = command
                    .get_subcommands()
                    .find(|child| {
                        child.get_name() == value
                            || child.get_all_aliases().any(|alias| alias == value)
                    })
                    .cloned();
                let Some(child) = child else {
                    unmatched = Some(index);
                    break;
                };
                path.push(child.get_name().to_owned());
                command = child;
                index += 1;
            }
        }
    }
    (path.join(" "), command, unmatched)
}

fn shell_join(words: &[String]) -> String {
    words
        .iter()
        .map(|word| {
            if !word.is_empty()
                && word.chars().all(|character| {
                    character.is_ascii_alphanumeric() || "-_./:=@%+,".contains(character)
                })
            {
                word.clone()
            } else {
                format!("'{}'", word.replace('\'', "'\\''"))
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

fn suggested_subcommand(error: &clap::Error) -> Option<String> {
    let value = error.get(ContextKind::SuggestedSubcommand)?;
    if let ContextValue::Strings(values) = value {
        return values.last().cloned();
    }
    if let ContextValue::String(value) = value {
        return Some(value.clone());
    }
    None
}

fn invalid_subcommand_report(error: &clap::Error, values: &[String]) -> Option<Report> {
    let Some(ContextValue::String(word)) = error.get(ContextKind::InvalidSubcommand) else {
        return None;
    };
    if error.kind() != ErrorKind::InvalidSubcommand {
        return None;
    }
    let (path, command, index) = clap_command_position(values);
    let names = command
        .get_subcommands()
        .filter(|child| !child.is_hide_set())
        .map(|child| child.get_name().to_owned())
        .collect::<Vec<_>>();
    let fix = if path.is_empty() {
        format!("si has: {}", names.join(", "))
    } else {
        format!("si {path} has: {}", names.join(", "))
    };
    let suggestion = if word == "svc" && path == "svm" {
        Some("service".to_owned())
    } else {
        suggested_subcommand(error)
    };
    let next = suggestion.and_then(|suggestion| {
        let mut words = values.to_vec();
        let slot = words.get_mut(index?)?;
        *slot = suggestion;
        Some(format!("si {}", shell_join(&words)))
    });
    Some(Report {
        error: format!("unknown command {word}"),
        code: "invalid_arguments".to_owned(),
        fix,
        docs: docs::cli_page(top_level_command(values).as_deref()),
        next,
        field: None,
        usage: None,
    })
}

fn clap_report(error: &clap::Error, values: &[String]) -> Report {
    let rendered = error.to_string();
    let line = rendered.lines().next().unwrap_or_default().trim_end();
    let message = line
        .strip_prefix("error: ")
        .unwrap_or(line)
        .trim()
        .to_owned();
    let (path, mut command) = clap_command(values);
    let usage = command.render_usage().to_string();
    Report {
        error: message,
        code: "invalid_arguments".to_owned(),
        fix: help_fix(&path),
        docs: docs::cli_page(top_level_command(values).as_deref()),
        next: None,
        field: None,
        usage: Some(usage.trim().to_owned()),
    }
}

fn clap_failure(error: &clap::Error, values: &[String]) -> u8 {
    if matches!(
        error.kind(),
        ErrorKind::DisplayHelpOnMissingArgumentOrSubcommand | ErrorKind::DisplayHelp
    ) {
        let (path, command) = clap_command(values);
        let root = Arguments::command();
        if (path.is_empty() || help::is_pure_group(&command)) && !help::hidden_path(&root, &path) {
            if let Err(failure) = help::print_index(&path, &command) {
                eprintln!("{failure}");
                return 1;
            }
            return 0;
        }
        if let Err(failure) = error.print() {
            eprintln!("{failure}");
            return 1;
        }
        return if error.use_stderr() { 2 } else { 0 };
    }
    if error.kind() == ErrorKind::DisplayVersion {
        if let Err(failure) = error.print() {
            eprintln!("{failure}");
            return 1;
        }
        return 0;
    }
    let report =
        invalid_subcommand_report(error, values).unwrap_or_else(|| clap_report(error, values));
    let json_output = values.iter().any(|value| value == "--json");
    emit_failure(&report, json_output);
    2
}

/// One refusal in the G2 shape: every field is present, `next` only when known, and `prevent` is never printed.
struct Report {
    error: String,
    code: String,
    fix: String,
    docs: String,
    next: Option<String>,
    field: Option<String>,
    usage: Option<String>,
}

fn generic_cli_fix(message: &str) -> String {
    format!("retry; if it repeats, run si feedback \"{message}\"")
}

fn cli_error_report(message: &str) -> Report {
    Report {
        error: message.to_owned(),
        code: "cli_error".to_owned(),
        fix: generic_cli_fix(message),
        docs: docs::error_page("cli_error"),
        next: None,
        field: None,
        usage: None,
    }
}

fn upstream_report(status: u16) -> Report {
    Report {
        error: format!("The service failed to answer (HTTP {status})."),
        code: "upstream_error".to_owned(),
        fix: "retry in a few seconds".to_owned(),
        docs: docs::error_page("upstream_error"),
        next: None,
        field: None,
        usage: None,
    }
}

fn command_docs() -> String {
    match current_command_path().split_whitespace().next() {
        Some(command) => docs::cli_page(Some(command)),
        None => docs::error_page("invalid_arguments"),
    }
}

fn project_not_found_fix() -> String {
    match current_project_reference() {
        Some(project) => format!("The project \"{project}\" is not in your organization."),
        None => "Name a project with --project.".to_owned(),
    }
}

fn svm_not_found_fix(api: &auth::ApiError) -> String {
    let Some(reference) = current_svm_reference() else {
        return api.report_fix();
    };
    if reference.contains('.') {
        let suffix = current_host_suffix();
        return format!("{reference} is not an SVM address; addresses are <name>-<tail>{suffix}.");
    }
    let project = match current_project_reference() {
        Some(project) => format!("in project {project}"),
        None => "in this project".to_owned(),
    };
    if client::is_svm_id(&reference) {
        format!("No SVM has the id \"{reference}\" {project}.")
    } else {
        format!("No SVM named \"{reference}\" {project}.")
    }
}

fn report_of(error: &(dyn std::error::Error + 'static)) -> Report {
    if let Some(api) = error.downcast_ref::<auth::ApiError>() {
        if api.code().is_none()
            && let Some(status) = api.status()
            && status.is_server_error()
        {
            return upstream_report(status.as_u16());
        }
        if let Some(code) = api.code() {
            let (fix, next) = match code {
                "project_not_found" => (
                    project_not_found_fix(),
                    Some("si org project ls".to_owned()),
                ),
                "svm_not_found" => (svm_not_found_fix(api), Some("si svm ls".to_owned())),
                "project_required" => (api.report_fix(), Some("si org project ls".to_owned())),
                _ => (api.report_fix(), None),
            };
            return Report {
                error: api.message().to_owned(),
                code: code.to_owned(),
                fix,
                docs: api.report_docs(),
                next,
                field: api.field().map(str::to_owned),
                usage: None,
            };
        }
        return cli_error_report(api.message());
    }
    if let Some(failure) = error.downcast_ref::<images::SnapshotFailure>() {
        return Report {
            error: failure.message.clone(),
            code: failure.code.clone(),
            fix: failure.fix.clone(),
            docs: docs::error_page(&failure.code),
            next: failure.next.clone(),
            field: None,
            usage: failure.detail.clone(),
        };
    }
    if error.downcast_ref::<copy::LocalError>().is_some() {
        return Report {
            error: error.to_string(),
            code: "invalid_arguments".to_owned(),
            fix: "Check the local path.".to_owned(),
            docs: command_docs(),
            next: None,
            field: None,
            usage: None,
        };
    }
    if let Some(failure) = error.downcast_ref::<Failure>() {
        let fix = if failure.fix.is_empty() {
            generic_cli_fix(&failure.message)
        } else {
            failure.fix.clone()
        };
        if let Some(code) = &failure.error_code {
            let docs = if code == "invalid_arguments" {
                command_docs()
            } else {
                docs::error_page(code)
            };
            return Report {
                error: failure.message.clone(),
                code: code.clone(),
                fix,
                docs,
                next: failure.next.clone(),
                field: None,
                usage: None,
            };
        }
        return Report {
            error: failure.message.clone(),
            code: "cli_error".to_owned(),
            fix,
            docs: docs::error_page("cli_error"),
            next: failure.next.clone(),
            field: None,
            usage: None,
        };
    }
    cli_error_report(&error.to_string())
}

fn emit_failure(report: &Report, json_output: bool) {
    if json_output {
        let mut body = json!({
            "error": &report.error,
            "code": &report.code,
            "fix": &report.fix,
            "docs": &report.docs,
        });
        if let Some(object) = body.as_object_mut() {
            if let Some(next) = report.next.as_deref().filter(|value| !value.is_empty()) {
                object.insert("next".to_owned(), json!(next));
            }
            if let Some(field) = report.field.as_deref() {
                object.insert("field".to_owned(), json!(field));
            }
        }
        eprintln!("{body}");
    } else {
        let field = report
            .field
            .as_deref()
            .map_or_else(String::new, |field| format!(" [field: {field}]"));
        eprintln!("error: {} ({}){field}", report.error, report.code);
        eprintln!("  fix: {}", report.fix);
        if let Some(next) = report.next.as_deref().filter(|value| !value.is_empty()) {
            eprintln!("  next: {next}");
        }
        eprintln!("  docs: {}", report.docs);
        if let Some(usage) = report.usage.as_deref() {
            eprintln!("{usage}");
        }
    }
}

fn help_fix(path: &str) -> String {
    let suffix = if path.is_empty() {
        String::new()
    } else {
        format!(" {path}")
    };
    format!("run si{suffix} --help")
}

// The commands that moved under `si svm` or `si setup` in 0.10.0; this table is removed in 0.11.0.
const MOVED_SVM_COMMANDS: [(&str, &str); 13] = [
    ("create", "svm create"),
    ("ls", "svm ls"),
    ("list", "svm ls"),
    ("use", "svm default"),
    ("shell", "svm shell"),
    ("exec", "svm exec"),
    ("cp", "svm cp"),
    ("job", "svm job"),
    ("agent", "svm agent"),
    ("port", "svm port"),
    ("rm", "svm rm"),
    ("snapshot", "svm snapshot"),
    ("toolsets", "svm toolsets"),
];
const MOVED_SVM_FIX: &str = "SVM commands live under si svm since 0.10.0.";
const MOVED_SSH_FIX: &str = "Tools on this computer are set up with si setup since 0.10.0.";

fn first_command_word(values: &[String]) -> Option<usize> {
    let mut index = 0;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            value if value.starts_with('-') => return None,
            _ => return Some(index),
        }
    }
    None
}

fn next_command_word(values: &[String], mut index: usize) -> Option<(usize, String)> {
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with('-') => index += 1,
            _ => return Some((index, value.clone())),
        }
    }
    None
}

/// The words of `si svm port forward` for the `port forward --stdio` form that a 0.9 ssh config runs, or `None` for any other command line.
fn ssh_config_proxy(values: &[String]) -> Option<Vec<String>> {
    match values {
        [port, forward, rest @ ..]
            if port == "port"
                && forward == "forward"
                && rest.iter().any(|value| value == "--stdio") =>
        {
            Some(
                ["svm", "port", "forward"]
                    .into_iter()
                    .map(str::to_owned)
                    .chain(rest.iter().cloned())
                    .collect(),
            )
        }
        _ => None,
    }
}

fn moved_command(values: &[String]) -> Option<Report> {
    let index = first_command_word(values)?;
    let word = values.get(index)?.as_str();
    let (old, new, fix, removed) =
        if let Some((_, new)) = MOVED_SVM_COMMANDS.iter().find(|(old, _)| *old == word) {
            (word.to_owned(), *new, MOVED_SVM_FIX, vec![index])
        } else if word == "ssh" {
            match next_command_word(values, index + 1) {
                Some((second_index, second)) if second == "setup" => (
                    "ssh setup".to_owned(),
                    "setup ssh",
                    MOVED_SSH_FIX,
                    vec![index, second_index],
                ),
                Some(_) => return None,
                None => (
                    "ssh setup".to_owned(),
                    "setup ssh",
                    MOVED_SSH_FIX,
                    vec![index],
                ),
            }
        } else {
            return None;
        };
    let mut words = Vec::new();
    for (word_index, word) in values.iter().enumerate() {
        if word_index == index {
            words.extend(new.split_whitespace().map(str::to_owned));
        } else if !removed.contains(&word_index) {
            words.push(word.clone());
        }
    }
    Some(Report {
        error: format!("si {old} moved to si {new}"),
        code: "invalid_arguments".to_owned(),
        fix: fix.to_owned(),
        docs: docs::cli_page(None),
        next: Some(format!("si {}", shell_join(&words))),
        field: None,
        usage: None,
    })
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
    // `si ssh setup` of 0.9 wrote `ProxyCommand "<si>" port forward --stdio %h 22` into ~/.ssh/config, which si does not rewrite: that form runs
    // as `si svm port forward` for good, unlike the other moved commands, so ssh, scp and editors keep reaching SVMs after an update.
    let proxy = ssh_config_proxy(&values);
    let values = proxy.clone().unwrap_or(values);
    if let Some(report) = moved_command(&values) {
        let json_output = values.iter().any(|value| value == "--json");
        emit_failure(&report, json_output);
        return 2;
    }
    let mut root = Arguments::command();
    root.build();
    if let Some((path, command)) = help::index_request(&root, &values) {
        if let Err(error) = help::print_index(&path, &command) {
            eprintln!("{error}");
            return 1;
        }
        return 0;
    }
    let command = help::augment_output_help(Arguments::command(), "");
    let arguments_os: Vec<std::ffi::OsString> = match &proxy {
        Some(words) => std::iter::once("si".into())
            .chain(words.iter().map(Into::into))
            .collect(),
        None => std::env::args_os().collect(),
    };
    let matches = match command.try_get_matches_from(arguments_os) {
        Ok(matches) => matches,
        Err(error) => return clap_failure(&error, &values),
    };
    let arguments = match Arguments::from_arg_matches(&matches) {
        Ok(arguments) => arguments,
        Err(error) => return clap_failure(&error, &values),
    };
    let command = command_path(&matches);
    set_command_path(&command);
    set_project_reference(arguments.project.as_deref());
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
        Command::Update { check, .. } => update::run(arguments.json, *check),
        Command::Svm { command } => svm::run(command, arguments.json, arguments.project.as_deref()),
        Command::Org { command } => org(command, arguments.json, arguments.project.as_deref()),
        Command::Setup { command } => ssh::run(command, arguments.json),
        Command::Feedback { text } => feedback::run(text, arguments.json),
        Command::Schema { name } => schema::run(name.as_deref()),
        Command::Telemetry { command } => telemetry::run(command, arguments.json),
    };
    let (code, error_code) = match result {
        Ok(code) => (code, None),
        Err(error) => {
            let report = report_of(error.as_ref());
            emit_failure(&report, arguments.json);
            let code = match error.downcast_ref::<images::SnapshotFailure>() {
                Some(failure) => failure.exit_code,
                None => auth::exit_code(error.as_ref()),
            };
            (code, Some(report.code.clone()))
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
        OrgCommand::Usage { from, to } => {
            usage::run(from.as_deref(), to.as_deref(), json_output, project)
        }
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
    let path = current_command_path();
    usage_with_fix(message, help_fix(&path))
}

fn usage_with_fix(
    message: impl Into<String>,
    fix: impl Into<String>,
) -> Box<dyn std::error::Error> {
    refusal("invalid_arguments", message, fix, None)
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

#[cfg(test)]
mod tests {
    use super::{Arguments, Report, clap_report, invalid_subcommand_report};
    use clap::{CommandFactory, error::ErrorKind};

    fn text(report: &Report) -> String {
        let field = report
            .field
            .as_deref()
            .map_or_else(String::new, |field| format!(" [field: {field}]"));
        let mut text = format!(
            "error: {} ({}){field}\n  fix: {}\n",
            report.error, report.code, report.fix
        );
        if let Some(next) = &report.next {
            text.push_str("  next: ");
            text.push_str(next);
            text.push('\n');
        }
        text.push_str("  docs: ");
        text.push_str(&report.docs);
        text.push('\n');
        if let Some(usage) = &report.usage {
            text.push_str(usage);
            text.push('\n');
        }
        text
    }

    fn collect_output_paths(
        command: &clap::Command,
        prefix: &str,
        running: &mut Vec<String>,
        all: &mut Vec<String>,
    ) {
        for child in command.get_subcommands() {
            if child.is_hide_set() {
                continue;
            }
            let path = if prefix.is_empty() {
                child.get_name().to_owned()
            } else {
                format!("{prefix} {}", child.get_name())
            };
            all.push(path.clone());
            if crate::help::command_runs(child) {
                running.push(path.clone());
            }
            collect_output_paths(child, &path, running, all);
        }
    }

    #[test]
    fn every_running_command_has_an_output_entry() {
        let mut command = Arguments::command();
        command.build();
        let mut running = Vec::new();
        let mut all = Vec::new();
        collect_output_paths(&command, "", &mut running, &mut all);
        for path in &running {
            assert!(
                crate::outputs::entry(path).is_some(),
                "outputs.toml: missing {path}"
            );
        }
        for entry in crate::outputs::OUTPUTS {
            assert!(
                running.iter().any(|path| path == entry.path),
                "outputs.toml: unknown command {}",
                entry.path
            );
            assert!(
                all.iter().any(|path| path == entry.path),
                "outputs.toml: hidden command {}",
                entry.path
            );
        }
    }

    #[test]
    fn unknown_svc_gets_the_service_command() {
        let values = vec!["svm".to_owned(), "svc".to_owned(), "ls".to_owned()];
        let mut command = super::Arguments::command();
        command.build();
        let error = command
            .try_get_matches_from(["si", "svm", "svc", "ls"])
            .err()
            .unwrap_or_else(|| clap::Error::raw(ErrorKind::InvalidSubcommand, "missing"));
        let report = invalid_subcommand_report(&error, &values)
            .unwrap_or_else(|| clap_report(&error, &values));
        let text = text(&report);
        assert!(
            text.starts_with("error: unknown command svc (invalid_arguments)\n  fix: si svm has: ")
        );
        assert!(text.contains("  next: si svm service ls\n"));
        assert!(!text.contains("Usage:"));
        assert!(text.ends_with("  docs: https://slashinfra.com/docs/cli/svm.md\n"));
    }
}
