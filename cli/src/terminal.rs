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
        websocket_base(&connection.request_base()),
        query(arguments, None, None, &[])
    );
    let name = svm.unwrap_or(&id);
    match run_session(
        &url,
        &url,
        &connection,
        SessionMode::Plain(program),
        keep_awake,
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
        let name = generated_name();
        let end = match run_session(
            &create_attach_url(&connection.request_base(), &name),
            &attach_url(&connection.request_base(), &name),
            &connection,
            SessionMode::Persistent,
            keep_awake,
        ) {
            Ok(end) => end,
            Err(error) => {
                if let Err(cleanup_error) = cleanup(&connection, &name) {
                    eprintln!("si: could not remove terminal {name}: {cleanup_error}");
                }
                return Err(error);
            }
        };
        return finish_generated(&connection, &name, &reference, end);
    };
    let generated = is_generated_shell(&connection, name)?;
    let url = attach_url(&connection.request_base(), name);
    let end = run_session(&url, &url, &connection, SessionMode::Persistent, keep_awake)?;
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
    let url = attach_url(&connection.request_base(), name);
    let end = run_session(&url, &url, &connection, SessionMode::Persistent, false)?;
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

/// The stable view of one terminal.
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

/// `shell-` and six of `a-z0-9`; a collision with a live or finished terminal is a guest refusal.
fn generated_name() -> String {
    let entropy = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |duration| duration.as_nanos());
    let digest = Sha256::digest(format!("{entropy}:{}", std::process::id()).as_bytes());
    let mut suffix = String::new();
    for byte in digest.iter().take(6) {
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

/// Ends and removes a generated terminal in one detached background request.
fn cleanup(connection: &Connection, name: &str) -> Result<()> {
    let base = connection.request_base();
    let resource = connection.request_resource();
    crate::background::spawn_terminal_cleanup(&base, resource.as_deref(), name)
}

/// The one detached request that kills and removes a generated terminal; the guest's reaper removes anything left.
pub(super) fn cleanup_remote(base: &str, resource: Option<&str>, name: &str) -> Result<()> {
    let client = crate::oauth::http_client(std::time::Duration::from_secs(35))?;
    let script = format!(r#"{TERMINAL_PATH} kill "$1"; {TERMINAL_PATH} rm "$1""#);
    let words = vec!["-lc".to_owned(), script, "si".to_owned(), name.to_owned()];
    let url = format!("{base}/bin/bash?{}", query(&words, None, None, &[]));
    let mut refreshed = false;
    loop {
        let headers = crate::oauth::auth_headers(&client, resource)?;
        let response = headers
            .apply(client.post(&url))
            .header("content-type", "application/octet-stream")
            .send()?;
        if !refreshed
            && crate::oauth::is_invalid_token(response.status(), response.headers())
            && headers.invalidate()?
        {
            refreshed = true;
            continue;
        }
        let _response = crate::auth::check_login_response(&headers, response)?;
        return Ok(());
    }
}

fn still_running(reference: &str, name: &str) {
    eprintln!(
        "terminal {name} is still running on {reference}; si shell {reference} --name {name} resumes it"
    );
}

fn create_attach_url(base: &str, name: &str) -> String {
    format!(
        "{}/bin/terminal?name={}&create=1&label={}",
        websocket_base(base),
        encode(name),
        encode("origin=si-shell")
    )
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
