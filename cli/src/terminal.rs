mod session;
mod tty;

use crate::{
    Result,
    client::{Connection, encode, query},
    commands::TerminalCommand,
    guest::{self, TERMINAL_PATH},
    json::{age, now_ms, table, write_json},
};
use serde::Deserialize;
use serde_json::Value;
use session::{End, SessionMode, run_session};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    io::{self, IsTerminal},
    time::{SystemTime, UNIX_EPOCH},
};
use tty::status;

pub(super) fn open(
    svm: Option<&str>,
    program: &str,
    arguments: &[String],
    project: Option<&str>,
    keep_awake: bool,
) -> Result<u8> {
    require_terminal()?;
    let (connection, id) = Connection::svm_target(svm, project)?;
    let url = format!(
        "{}/bin/{program}?{}",
        websocket_base(&connection.base),
        query(arguments, None, None, &[])
    );
    let name = svm.unwrap_or(&id);
    match run_session(
        &url,
        &connection,
        SessionMode::Plain(program),
        keep_awake,
        None,
    )? {
        End::Finished(code) => Ok(code),
        End::Interrupted => Ok(130),
        End::Stopped => Ok(1),
        End::Slept => {
            status("")?;
            eprintln!(
                "si: {name} went to sleep; run si shell {name} to wake it, or add --keep-awake to keep it awake"
            );
            Ok(0)
        }
        End::Lost(error) => {
            status("")?;
            Err(error.into())
        }
    }
}

/// `si shell`: a persistent terminal that a reconnect reattaches to, created under a generated name unless `--name` names one.
pub(super) fn shell(
    svm: Option<&str>,
    name: Option<&str>,
    keep_awake: bool,
    project: Option<&str>,
) -> Result<u8> {
    require_terminal()?;
    let (connection, _) = Connection::svm_target(svm, project)?;
    let reference = connection.svm.clone();
    let Some(name) = name else {
        let terminals = list_terminals(&connection)?;
        let notice = detached_line(&reference, &terminals);
        let name = create_shell(&connection, &terminals)?;
        let end = run_session(
            &attach_url(&connection.base, &name),
            &connection,
            SessionMode::Persistent,
            keep_awake,
            notice.as_deref(),
        )?;
        return finish_generated(&connection, &name, &reference, end);
    };
    let generated = is_generated_shell(&connection, name)?;
    let end = run_session(
        &attach_url(&connection.base, name),
        &connection,
        SessionMode::Persistent,
        keep_awake,
        None,
    )?;
    if generated {
        finish_generated(&connection, name, &reference, end)
    } else {
        finish_named(&reference, name, end)
    }
}

/// `si agent attach`: the kept terminal of a session, without the generated-shell lifecycle.
pub(super) fn attach(svm: Option<&str>, name: &str, project: Option<&str>) -> Result<u8> {
    require_terminal()?;
    let (connection, _) = Connection::svm_target(svm, project)?;
    let reference = connection.svm.clone();
    let end = run_session(
        &attach_url(&connection.base, name),
        &connection,
        SessionMode::Persistent,
        false,
        None,
    )?;
    match end {
        End::Finished(code) => Ok(code),
        End::Interrupted => Ok(130),
        End::Stopped => Ok(1),
        End::Slept => {
            still_running(&reference, name);
            Ok(0)
        }
        End::Lost(error) => {
            still_running(&reference, name);
            Err(error.into())
        }
    }
}

/// One console command of `si svm terminal`: every one is an argv call of the guest's `terminal` program.
pub(super) fn command(
    svm: Option<&str>,
    command: &TerminalCommand,
    json: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::svm(svm, project)?;
    match command {
        TerminalCommand::Ls => {
            let (code, output) = guest::run(
                &connection,
                TERMINAL_PATH,
                &words(&["ls", "--json", "--all"]),
            )?;
            if code != 0 {
                print!("{output}");
                return Ok(code);
            }
            let terminals: Vec<Terminal> = serde_json::from_str(&output)?;
            if json {
                write_json(&serde_json::from_str::<Value>(&output)?)?;
            } else {
                let now = now_ms();
                table(
                    &["NAME", "COMMAND", "STATE", "DETACHED"],
                    terminals
                        .iter()
                        .map(|terminal| {
                            vec![
                                terminal.name.clone(),
                                terminal.command_text(),
                                terminal.state.clone(),
                                terminal
                                    .detached_ms
                                    .map_or_else(|| "-".into(), |detached| age(now, detached)),
                            ]
                        })
                        .collect(),
                )?;
            }
            Ok(0)
        }
        TerminalCommand::New { name, command } => {
            let mut arguments = vec!["new".to_owned()];
            if let Some(name) = name {
                arguments.extend(["--name".to_owned(), name.clone()]);
            }
            if !command.is_empty() {
                arguments.push("--".to_owned());
                arguments.extend(command.clone());
            }
            let (code, output) = guest::run(&connection, TERMINAL_PATH, &arguments)?;
            if code != 0 {
                print!("{output}");
                return Ok(code);
            }
            let answer: Value = serde_json::from_str(&output)?;
            if json {
                write_json(&answer)?;
            } else {
                println!(
                    "{}",
                    answer.get("name").and_then(Value::as_str).unwrap_or("-")
                );
            }
            Ok(0)
        }
        TerminalCommand::Read { name, lines } => {
            let mut arguments = vec!["read".to_owned(), name.clone()];
            if let Some(lines) = lines {
                arguments.extend(["--lines".to_owned(), lines.to_string()]);
            }
            passthrough(&connection, &arguments)
        }
        TerminalCommand::Send { name, text } => passthrough(
            &connection,
            &["send".to_owned(), name.clone(), text.clone()],
        ),
        TerminalCommand::Keys { name, keys } => {
            let mut arguments = vec!["keys".to_owned(), name.clone()];
            arguments.extend(keys.iter().cloned());
            passthrough(&connection, &arguments)
        }
        TerminalCommand::Kill { name } => {
            passthrough(&connection, &["kill".to_owned(), name.clone()])
        }
        TerminalCommand::Rm { name } => passthrough(&connection, &["rm".to_owned(), name.clone()]),
    }
}

fn passthrough(connection: &Connection, words: &[String]) -> Result<u8> {
    let (code, output) = guest::run(connection, TERMINAL_PATH, words)?;
    print!("{output}");
    Ok(code)
}

/// The stable view of one terminal, with the detach time that the guest program adds for `si shell`'s line.
#[derive(Deserialize)]
struct Terminal {
    name: String,
    #[serde(default)]
    command: Vec<String>,
    #[serde(default)]
    state: String,
    #[serde(default)]
    labels: BTreeMap<String, String>,
    #[serde(default)]
    detached_ms: Option<u64>,
}

impl Terminal {
    fn command_text(&self) -> String {
        if self.command.is_empty() {
            "-".into()
        } else {
            self.command.join(" ")
        }
    }

    /// The program of the command, without its arguments or directory: the parenthetical of the detached-shell line.
    fn command_name(&self) -> String {
        self.command
            .first()
            .and_then(|word| word.rsplit('/').next())
            .filter(|name| !name.is_empty())
            .unwrap_or("-")
            .to_owned()
    }
}

fn list_terminals(connection: &Connection) -> Result<Vec<Terminal>> {
    let (code, output) = guest::run(
        connection,
        TERMINAL_PATH,
        &words(&["ls", "--json", "--all"]),
    )?;
    if code != 0 {
        return Err(format!("the SVM could not list its terminals: {}", output.trim()).into());
    }
    Ok(serde_json::from_str(&output)?)
}

/// The one line before a new persistent shell when kept `shell-*` terminals have no viewer. It is written after the
/// first screen of the attach: that screen starts with a clear, which would erase a line written before it.
fn detached_line(reference: &str, terminals: &[Terminal]) -> Option<String> {
    let mut detached: Vec<&Terminal> = terminals
        .iter()
        .filter(|terminal| {
            terminal.detached_ms.is_some()
                && terminal.state == "running"
                && terminal.name.starts_with("shell-")
        })
        .collect();
    if detached.is_empty() {
        return None;
    }
    detached.sort_by_key(|terminal| std::cmp::Reverse(terminal.detached_ms.unwrap_or_default()));
    let now = now_ms();
    let listed = detached
        .iter()
        .take(3)
        .map(|terminal| {
            format!(
                "{} ({}, {})",
                terminal.name,
                terminal.command_name(),
                age(now, terminal.detached_ms.unwrap_or_default())
            )
        })
        .collect::<Vec<_>>()
        .join(", ");
    let listed = if detached.len() > 3 {
        format!("{listed}, and {} more", detached.len() - 3)
    } else {
        listed
    };
    let count = detached.len();
    if count == 1 {
        let name = detached
            .first()
            .map_or("-", |terminal| terminal.name.as_str());
        Some(format!(
            "{reference} has 1 detached shell: {listed}; si shell {reference} --name {name} resumes it"
        ))
    } else {
        Some(format!(
            "{reference} has {count} detached shells: {listed}; si shell {reference} --name <name> resumes one"
        ))
    }
}

/// Whether a `--name` terminal is a generated shell that the end table removes when its program ends: its name and
/// its label say so, even when this `si` resumes a terminal that another window started.
fn is_generated_shell(connection: &Connection, name: &str) -> Result<bool> {
    let (code, output) = guest::run(connection, TERMINAL_PATH, &words(&["get", name, "--json"]))?;
    if code == 3 {
        return Ok(false);
    }
    if code != 0 {
        return Err(format!("terminal {name}: {}", output.trim()).into());
    }
    let terminal: Terminal = serde_json::from_str(&output)?;
    Ok(terminal.name.starts_with("shell-")
        && terminal
            .labels
            .get("origin")
            .is_some_and(|origin| origin == "si-shell"))
}

/// Starts the login-shell terminal of a generated name, labelled so the reaper ends it after an hour without a viewer.
fn create_shell(connection: &Connection, terminals: &[Terminal]) -> Result<String> {
    let mut last = String::new();
    for _ in 0..5 {
        let name = generated_name();
        if terminals.iter().any(|terminal| terminal.name == name) {
            continue;
        }
        let arguments = words(&["new", "--name", &name, "--label", "origin=si-shell"]);
        let (code, output) = guest::run(connection, TERMINAL_PATH, &arguments)?;
        if code == 0 {
            let answer: Value = serde_json::from_str(&output)?;
            return Ok(answer
                .get("name")
                .and_then(Value::as_str)
                .unwrap_or(&name)
                .to_owned());
        }
        last = output;
    }
    Err(format!("cannot start a terminal: {}", last.trim()).into())
}

/// `shell-` and four of `a-z0-9`; a collision with a live or finished terminal retries with another name.
fn generated_name() -> String {
    let entropy = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |duration| duration.as_nanos());
    let digest = Sha256::digest(format!("{entropy}:{}", std::process::id()).as_bytes());
    let mut suffix = String::new();
    for byte in digest.iter().take(4) {
        let digit = u32::from(*byte) % 36;
        if let Some(character) = char::from_digit(digit, 36) {
            suffix.push(character);
        }
    }
    format!("shell-{suffix}")
}

fn finish_generated(connection: &Connection, name: &str, reference: &str, end: End) -> Result<u8> {
    match end {
        End::Finished(code) => {
            cleanup(connection, name)?;
            Ok(code)
        }
        End::Interrupted => {
            cleanup(connection, name)?;
            Ok(130)
        }
        End::Stopped => {
            cleanup(connection, name)?;
            Ok(1)
        }
        End::Slept => {
            still_running(reference, name);
            Ok(0)
        }
        End::Lost(error) => {
            still_running(reference, name);
            Err(error.into())
        }
    }
}

fn finish_named(reference: &str, name: &str, end: End) -> Result<u8> {
    match end {
        End::Finished(code) => Ok(code),
        End::Interrupted => Ok(130),
        End::Stopped => Ok(1),
        End::Slept => {
            still_running(reference, name);
            Ok(0)
        }
        End::Lost(error) => {
            still_running(reference, name);
            Err(error.into())
        }
    }
}

/// Ends and removes a generated terminal; a terminal that already ended has no process to kill.
fn cleanup(connection: &Connection, name: &str) -> Result<()> {
    for command in ["kill", "rm"] {
        let (code, output) = guest::run(connection, TERMINAL_PATH, &words(&[command, name]))?;
        if code != 0 && code != 3 {
            return Err(format!("terminal {name}: {}", output.trim()).into());
        }
    }
    Ok(())
}

fn still_running(reference: &str, name: &str) {
    eprintln!(
        "terminal {name} is still running on {reference}; si shell {reference} --name {name} resumes it"
    );
}

fn attach_url(base: &str, name: &str) -> String {
    format!(
        "{}/bin/terminal?name={}",
        websocket_base(base),
        encode(name)
    )
}

fn websocket_base(base: &str) -> String {
    base.replacen("https://", "wss://", 1)
        .replacen("http://", "ws://", 1)
}

fn words(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| (*value).to_owned()).collect()
}

pub(super) fn require_terminal() -> Result<()> {
    if io::stdin().is_terminal() {
        Ok(())
    } else {
        Err("this command needs an interactive terminal; for a pipe or a script run si exec <svm> -- <program>".into())
    }
}
