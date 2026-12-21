//! `si svm agent`: run, resume, attach and list the coding-agent sessions of an SVM through the guest's `agent` program.

use crate::{
    Result,
    client::Connection,
    commands::Agent,
    copy::quote,
    guest::{self, AGENT_PATH},
    job::{follow_log, start_job},
    json::{age, now_ms, table, write_json},
    usage,
};
use reqwest::Method;
use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize)]
struct Session {
    session: String,
    agent: String,
    state: String,
    name: String,
    cwd: String,
    updated_ms: u64,
}

pub(super) fn run(command: &Agent, json: bool, project: Option<&str>) -> Result<u8> {
    match command {
        Agent::Sessions { svm, agent } => {
            let connection = Connection::svm(svm.as_deref(), project)?;
            let rows = sessions(&connection)?
                .into_iter()
                .filter(|row| agent.as_ref().is_none_or(|agent| agent == &row.agent))
                .collect::<Vec<_>>();
            if json {
                write_json(&serde_json::to_value(&rows)?)?;
            } else if rows.is_empty() {
                eprintln!("no agent sessions; run si svm agent run m1 --agent claude -- 'hi'");
            } else {
                let now = now_ms();
                table(
                    &["SESSION", "AGENT", "STATE", "NAME", "CWD", "UPDATED"],
                    rows.into_iter()
                        .map(|row| {
                            vec![
                                if row.session.is_empty() {
                                    "-".into()
                                } else {
                                    row.session
                                },
                                row.agent,
                                row.state,
                                row.name,
                                row.cwd,
                                format!("{} ago", age(now, row.updated_ms)),
                            ]
                        })
                        .collect(),
                )?;
            }
            Ok(0)
        }
        Agent::Run {
            svm,
            agent,
            cwd,
            prompt,
        } => {
            let prompt = prompt_text(prompt)?;
            let connection = Connection::svm(svm.as_deref(), project)?;
            let mut arguments = vec![
                AGENT_PATH.to_owned(),
                "run".into(),
                "--agent".into(),
                agent.clone(),
            ];
            if let Some(cwd) = cwd {
                arguments.extend(["--cwd".into(), guest::resolve_path(cwd, false)]);
            }
            if json {
                arguments.push("--json".into());
            }
            job(&connection, &arguments, &prompt)
        }
        Agent::Send {
            svm,
            session,
            message,
        } => {
            let (svm, session) = svm_and_session(svm.as_deref(), session.as_deref())?;
            let prompt = prompt_text(message)?;
            let connection = Connection::svm(svm, project)?;
            let mut arguments = vec![AGENT_PATH.to_owned(), "send".into(), session.into()];
            if json {
                arguments.push("--json".into());
            }
            job(&connection, &arguments, &prompt)
        }
        Agent::Attach { svm, session } => {
            let (svm, session) = svm_and_session(svm.as_deref(), session.as_deref())?;
            let connection = Connection::svm(svm, project)?;
            let row = sessions(&connection)?
                .into_iter()
                .find(|row| row.session == session || row.name == session)
                .ok_or("no matching agent session; run si svm agent sessions")?;
            crate::terminal::attach(svm, &row.name, project)
        }
        Agent::Setup {
            svm,
            agent,
            dry_run,
            skip_key,
            yes,
        } => crate::agent_setup::run(
            svm.as_deref(),
            agent,
            skip_key,
            *dry_run,
            *yes,
            json,
            project,
        ),
    }
}

/// With a default SVM, `si svm agent send <session> -- <text>` gives only the session.
fn svm_and_session<'a>(
    svm: Option<&'a str>,
    session: Option<&'a str>,
) -> Result<(Option<&'a str>, &'a str)> {
    match (svm, session) {
        (Some(svm), Some(session)) => Ok((Some(svm), session)),
        (Some(session), None) | (None, Some(session)) => Ok((None, session)),
        (None, None) => Err(usage("give an agent session; run si svm agent sessions")),
    }
}

/// The prompt of a run or a send: the words after `--`, or standard input when they are a lone `-`.
fn prompt_text(words: &[String]) -> Result<String> {
    if words.is_empty() {
        return Err(usage(
            "give a prompt after --, or - to read it from standard input; run si svm agent --help",
        ));
    }
    if words == ["-"] {
        use std::io::IsTerminal;
        if std::io::stdin().is_terminal() {
            return Err(usage(
                "standard input is a terminal; give text or pipe it with -",
            ));
        }
        return crate::read_stdin();
    }
    Ok(words.join(" "))
}

/// Starts the guest `agent` call as a job and follows its output, so a dropped connection resumes the stream.
fn job(connection: &Connection, arguments: &[String], prompt: &str) -> Result<u8> {
    let temporary = tempfile::NamedTempFile::new()?;
    let path = format!(
        "/tmp/si-prompt-{}",
        temporary
            .path()
            .file_name()
            .ok_or("missing temporary filename")?
            .to_string_lossy()
    );
    connection.checked(Method::PUT, &path, prompt.as_bytes().to_vec())?;
    let script = format!(
        "{} -- \"$(cat {})\"; code=$?; rm -f {}; exit $code",
        arguments
            .iter()
            .map(|word| quote(word))
            .collect::<Vec<_>>()
            .join(" "),
        quote(&path),
        quote(&path)
    );
    let number = start_job(connection, &script, None, &[])?;
    follow_log(connection, number)
}

/// The session records of the guest's `agent sessions --json`, newest first.
fn sessions(connection: &Connection) -> Result<Vec<Session>> {
    let (code, output) = guest::run(
        connection,
        AGENT_PATH,
        &["sessions".to_owned(), "--json".to_owned()],
    )?;
    if code != 0 {
        return Err(format!(
            "the SVM could not list the agent sessions: {}",
            output.trim()
        )
        .into());
    }
    let mut rows: Vec<Session> = serde_json::from_str(&output)?;
    if rows
        .iter()
        .any(|row| !["claude", "codex", "opencode"].contains(&row.agent.as_str()))
    {
        return Err("the SVM sent an invalid agent session".into());
    }
    rows.sort_by_key(|row| std::cmp::Reverse(row.updated_ms));
    Ok(rows)
}
