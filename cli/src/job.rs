//! `si svm job`: background jobs, their logs, and the wait loop that a followed log shares with an agent run.

use crate::{
    Failure, Result,
    client::{Connection, exit_code, query, query_with_user},
    commands::Job,
    exec::execution_words,
    guest,
    json::write_json,
    svm::svm_and_value,
    usage,
};
use reqwest::Method;
use serde_json::json;
use std::{
    io::{self, IsTerminal, Write},
    time::{Duration, Instant},
};

pub(super) fn run(command: &Job, json: bool, project: Option<&str>) -> Result<u8> {
    match command {
        Job::Start(execution) => {
            execution_words(execution.command.as_ref(), &execution.program)?;
            let (connection, id) = Connection::svm_target(execution.svm.as_deref(), project)?;
            let cwd = execution
                .cwd
                .as_deref()
                .map(|cwd| guest::resolve_path(cwd, false));
            let outcome = if let Some(script) = &execution.command {
                start_job_outcome(
                    &connection,
                    script,
                    cwd.as_deref(),
                    &execution.env,
                    execution.user.as_deref(),
                )?
            } else {
                let words = [&["-q".into()][..], &execution.program].concat();
                let response = connection
                    .checked(
                        Method::POST,
                        &format!(
                            "/usr/bin/job?{}",
                            query_with_user(
                                &words,
                                cwd.as_deref(),
                                None,
                                &execution.env,
                                execution.user.as_deref(),
                            )
                        ),
                        vec![],
                    )
                    .map_err(|error| guest::cwd_error(error, cwd.as_deref()))?;
                job_start_response(response)?
            };
            match outcome {
                StartOutcome::Started(number) => {
                    if json {
                        write_json(&json!({"svm": connection.svm, "job": number}))?;
                    } else {
                        println!("{number}");
                        if io::stderr().is_terminal() {
                            eprintln!(
                                "job {number} started; si svm job logs {number} -f follows it, si svm job wait {number} waits for it"
                            );
                        }
                    }
                    Ok(0)
                }
                StartOutcome::NotStarted { exit_code, stderr } => {
                    if json {
                        write_json(&json!({
                            "svm": connection.svm,
                            "id": id,
                            "state": "not_started",
                            "exit_code": exit_code,
                            "stderr": keep_end(&stderr, 1024),
                        }))?;
                    } else {
                        eprintln!("The job did not start: {}", last_line(&stderr));
                    }
                    Ok(1)
                }
            }
        }
        Job::Ls { svm } => job_result(&Connection::svm(svm.as_deref(), project)?, &["ls".into()]),
        Job::Kill { svm, number } => {
            let (svm, number) = svm_and_value(
                svm.as_deref(),
                number.as_deref(),
                "give a job number",
                "run si svm job ls",
            )?;
            parse_number(number)?;
            job_result(
                &Connection::svm(svm, project)?,
                &["kill".into(), number.into()],
            )
        }
        Job::Logs {
            svm,
            number,
            follow,
        } => {
            let (svm, number) = svm_and_value(
                svm.as_deref(),
                number.as_deref(),
                "give a job number",
                "run si svm job ls",
            )?;
            let number = parse_number(number)?;
            let connection = Connection::svm(svm, project)?;
            if *follow {
                follow_log(&connection, number)?;
                Ok(0)
            } else {
                let mut response = connection.checked(
                    Method::GET,
                    &format!("/var/log/jobs/{number}.log"),
                    vec![],
                )?;
                io::copy(&mut response, &mut io::stdout().lock())?;
                Ok(0)
            }
        }
        Job::Wait {
            svm,
            number,
            timeout,
        } => {
            if *timeout == Some(0) {
                return Err(usage("--timeout needs a positive number of seconds"));
            }
            let (svm, number) = svm_and_value(
                svm.as_deref(),
                number.as_deref(),
                "give a job number",
                "run si svm job ls",
            )?;
            let (code, text) = wait_job(
                &Connection::svm(svm, project)?,
                parse_number(number)?,
                *timeout,
            )?;
            print!("{text}");
            Ok(code)
        }
    }
}

pub(super) fn parse_number(value: &str) -> Result<u64> {
    let value = value.trim();
    if value.is_empty() || !value.bytes().all(|character| character.is_ascii_digit()) {
        return Err(usage("not a job number; run si svm job ls"));
    }
    Ok(value.parse()?)
}

enum StartOutcome {
    Started(u64),
    NotStarted { exit_code: u8, stderr: String },
}

pub(super) fn start_job(
    connection: &Connection,
    script: &str,
    cwd: Option<&str>,
    env: &[String],
) -> Result<u64> {
    match start_job_outcome(connection, script, cwd, env, None)? {
        StartOutcome::Started(number) => Ok(number),
        StartOutcome::NotStarted { stderr, .. } => {
            Err(format!("The job did not start: {}", last_line(&stderr)).into())
        }
    }
}

fn start_job_outcome(
    connection: &Connection,
    script: &str,
    cwd: Option<&str>,
    env: &[String],
    user: Option<&str>,
) -> Result<StartOutcome> {
    if script.trim().is_empty() || script.len() > 1024 * 1024 {
        return Err(usage("the script must contain 1 byte to 1 MiB"));
    }
    let response = connection
        .checked(
            Method::POST,
            &format!(
                "/usr/bin/job?{}",
                query_with_user(&["-q".into()], cwd, None, env, user)
            ),
            script.as_bytes().to_vec(),
        )
        .map_err(|error| guest::cwd_error(error, cwd))?;
    job_start_response(response)
}

fn job_start_response(response: crate::timing::Response) -> Result<StartOutcome> {
    let exit_code = exit_code(&response, false)?;
    let body = response.text()?;
    if exit_code != 0 {
        return Ok(StartOutcome::NotStarted {
            exit_code,
            stderr: body,
        });
    }
    parse_number(&body)
        .map(StartOutcome::Started)
        .map_err(|error| format!("the SVM did not print a job number: {error}").into())
}

fn last_line(text: &str) -> &str {
    text.trim_end().rsplit('\n').next().unwrap_or("").trim()
}

/// The end of a failed job start's output within `max_bytes`, cut at a character boundary.
fn keep_end(text: &str, max_bytes: usize) -> String {
    if text.len() <= max_bytes {
        return text.to_owned();
    }
    let mut start = text.len() - max_bytes;
    while !text.is_char_boundary(start) {
        start += 1;
    }
    text.get(start..).unwrap_or("").to_owned()
}

fn job_result(connection: &Connection, words: &[String]) -> Result<u8> {
    let response = connection.checked(
        Method::POST,
        &format!("/usr/bin/job?{}", query(words, None, None, &[])),
        vec![],
    )?;
    let code = exit_code(&response, false)?;
    let text = response.text()?;
    if code == 0 {
        print!("{text}");
    } else {
        eprint!("{text}");
    }
    Ok(code)
}

pub(super) fn wait_job(
    connection: &Connection,
    number: u64,
    timeout: Option<u64>,
) -> Result<(u8, String)> {
    let started = Instant::now();
    loop {
        if timeout.is_some_and(|seconds| started.elapsed().as_secs() >= seconds) {
            return Err(Box::new(Failure {
                message: format!(
                    "job {number} did not end in {} s; run si svm job wait",
                    timeout.unwrap_or(0)
                ),
                code: 124,
                error_code: None,
                fix: String::new(),
                next: None,
            }));
        }
        let step = timeout.map_or(25, |seconds| {
            seconds
                .saturating_sub(started.elapsed().as_secs())
                .clamp(1, 25)
        });
        let response = connection.send(
            Method::POST,
            &format!(
                "/usr/bin/job?{}",
                query(&["wait".into(), number.to_string()], None, Some(step), &[])
            ),
            vec![],
        )?;
        if response
            .headers()
            .get("x-timeout")
            .is_some_and(|value| value == "1")
        {
            response.text()?;
            continue;
        }
        let response = connection.checked_response(response, "run si svm job ls")?;
        return Ok((exit_code(&response, false)?, response.text()?));
    }
}

pub(super) fn job_log(connection: &Connection, number: u64) -> Result<String> {
    let response = connection.checked_response(
        connection.send(Method::GET, &format!("/var/log/jobs/{number}.log"), vec![])?,
        "run si svm job ls",
    )?;
    Ok(response.text()?)
}

pub(super) fn follow_log(connection: &Connection, number: u64) -> Result<u8> {
    let (sender, receiver) = std::sync::mpsc::channel();
    // The CLI process owns the waiter. A failed log read must not join a job
    // that can run forever; returning the error ends this command's process.
    let waiter = connection.clone();
    std::thread::spawn(move || {
        let result = wait_job(&waiter, number, None).map_err(|error| error.to_string());
        if let Err(error) = sender.send(result) {
            eprintln!("cannot send job result: {error}");
        }
    });
    let mut offset = 0;
    loop {
        append_log(connection, number, &mut offset)?;
        match receiver.recv_timeout(Duration::from_millis(500)) {
            Ok(result) => {
                let (code, _) =
                    result.map_err(|error| -> Box<dyn std::error::Error> { error.into() })?;
                append_log(connection, number, &mut offset)?;
                return Ok(code);
            }
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => (),
            Err(error) => return Err(error.into()),
        }
    }
}

fn append_log(connection: &Connection, number: u64, offset: &mut u64) -> Result<()> {
    let url = format!("{}/var/log/jobs/{number}.log", connection.request_base());
    let range = format!("bytes={}-", *offset);
    let response = crate::auth::send(
        &connection.client,
        &Method::GET,
        &url,
        connection.request_resource().as_deref(),
        false,
        |request| request.header("range", &range),
    )?;
    if response.status().as_u16() == 416 {
        return Ok(());
    }
    let mut response = connection.checked_response(response, "run si svm job ls")?;
    let mut output = io::stdout().lock();
    *offset += io::copy(&mut response, &mut output)?;
    output.flush()?;
    Ok(())
}
