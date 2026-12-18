//! si, the SlashInfra command-line client: the entry points and the dispatch to one module per command group.

use clap::{CommandFactory, FromArgMatches, error::ErrorKind};
use commands::{Agent, Arguments, Command, Job, OrgCommand, Port};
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

/// The deepest clap command that the words name, with its path of canonical names.
fn clap_command(values: &[String]) -> (String, clap::Command) {
    let mut command = Arguments::command();
    command.build();
    let mut path = Vec::new();
    let mut index = 0;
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
                    break;
                };
                path.push(child.get_name().to_owned());
                command = child;
                index += 1;
            }
        }
    }
    (path.join(" "), command)
}

/// The index of `svc` after `svm` in an unknown-subcommand error, which G3 corrects to `service`.
fn unknown_svc_index(values: &[String], kind: ErrorKind) -> Option<usize> {
    if !matches!(
        kind,
        ErrorKind::InvalidSubcommand | ErrorKind::UnknownArgument
    ) {
        return None;
    }
    let mut words = Vec::new();
    let mut index = 0;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            value if value.starts_with('-') => index += 1,
            value => {
                words.push((index, value));
                index += 1;
                if words.len() >= 2 {
                    break;
                }
            }
        }
    }
    match words.as_slice() {
        [(_, "svm"), (svc_index, "svc")] => Some(*svc_index),
        _ => None,
    }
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

fn clap_report(error: &clap::Error, values: &[String]) -> Report {
    let rendered = error.to_string();
    let line = rendered.lines().next().unwrap_or_default().trim_end();
    let message = line
        .strip_prefix("error: ")
        .unwrap_or(line)
        .trim()
        .to_owned();
    let svc_index = unknown_svc_index(values, error.kind());
    let path_values = match svc_index.and_then(|index| values.get(..index)) {
        Some(prefix) => prefix,
        None => values,
    };
    let (path, mut command) = clap_command(path_values);
    let usage = command.render_usage().to_string();
    let mut fix = help_fix(&path);
    let mut next = None;
    if let Some(index) = svc_index {
        "The command is si svm service.".clone_into(&mut fix);
        let mut words = values.to_vec();
        if let Some(word) = words.get_mut(index) {
            "service".clone_into(word);
        }
        next = Some(format!("si {}", shell_join(&words)));
    }
    Report {
        error: message,
        code: "invalid_arguments".to_owned(),
        fix,
        docs: docs::cli_page(top_level_command(values).as_deref()),
        next,
        field: None,
        usage: Some(usage.trim().to_owned()),
    }
}

fn clap_failure(error: &clap::Error, values: &[String]) -> u8 {
    if !error.use_stderr() {
        if let Err(failure) = error.print() {
            eprintln!("{failure}");
            return 1;
        }
        return 0;
    }
    let report = clap_report(error, values);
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
                "svm_not_found" => (svm_not_found_fix(api), Some("si ls".to_owned())),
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
    if error.downcast_ref::<copy::LocalError>().is_some() {
        return Report {
            error: error.to_string(),
            code: "invalid_arguments".to_owned(),
            fix: "Check the local path.".to_owned(),
            docs: docs::cli_page(Some("cp")),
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
        Err(error) => return clap_failure(&error, &values),
    };
    let mut arguments = match Arguments::from_arg_matches(&matches) {
        Ok(arguments) => arguments,
        Err(error) => return clap_failure(&error, &values),
    };
    let command = command_path(&matches);
    set_command_path(&command);
    set_project_reference(arguments.project.as_deref());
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
            let report = report_of(error.as_ref());
            emit_failure(&report, arguments.json);
            (auth::exit_code(error.as_ref()), Some(report.code.clone()))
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
    use super::{Report, clap_report, unknown_svc_index};
    use clap::error::ErrorKind;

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

    #[test]
    fn unknown_svc_gets_the_service_command_and_its_usage_line() {
        let values = vec!["svm".to_owned(), "svc".to_owned(), "ls".to_owned()];
        assert_eq!(
            unknown_svc_index(&values, ErrorKind::InvalidSubcommand),
            Some(1)
        );
        let error = clap::Error::raw(
            ErrorKind::InvalidSubcommand,
            "unrecognized subcommand 'svc'",
        );
        let report = clap_report(&error, &values);
        assert_eq!(
            text(&report),
            "error: unrecognized subcommand 'svc' (invalid_arguments)\n  fix: The command is si svm service.\n  next: si svm service ls\n  docs: https://slashinfra.com/docs/cli/svm\nUsage: si svm [OPTIONS] <COMMAND>\n"
        );
    }
}
