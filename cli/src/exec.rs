//! `si svm exec`: run one program in an SVM.

use crate::{
    Result,
    client::{Connection, exit_code, query_with_user},
    commands::Execution,
    guest, usage,
};
use reqwest::Method;
use std::io::{self, Read};

pub(super) fn run(execution: &Execution, project: Option<&str>) -> Result<u8> {
    let (path, words) = execution_words(execution.command.as_ref(), &execution.program)?;
    if execution
        .timeout
        .is_some_and(|timeout| !(1..=30).contains(&timeout))
    {
        return Err(usage(
            "--timeout must be a whole number from 1 to 30 seconds; use si svm job start for longer work",
        ));
    }
    let connection = Connection::svm(execution.svm.as_deref(), project)?;
    let mut input = Vec::new();
    if stdin_is_data() {
        io::stdin().take(1024 * 1024 + 1).read_to_end(&mut input)?;
    }
    if input.len() > 1024 * 1024 {
        return Err(
            "standard input is more than the 1 MiB limit; write it to a file and use si svm cp"
                .into(),
        );
    }
    let cwd = execution
        .cwd
        .as_deref()
        .map(|cwd| guest::resolve_path(cwd, false));
    let mut response = connection
        .checked(
            Method::POST,
            &format!(
                "{path}?{}",
                query_with_user(
                    &words,
                    cwd.as_deref(),
                    execution.timeout,
                    &execution.env,
                    execution.user.as_deref(),
                )
            ),
            input,
        )
        .map_err(|error| guest::cwd_error(error, cwd.as_deref()))?;
    let code = exit_code(&response, true)?;
    if response
        .headers()
        .get("x-truncated")
        .is_some_and(|value| value == "1")
    {
        eprintln!("output truncated at 1 MiB; use si svm job start for longer output");
    }
    io::copy(&mut response, &mut io::stdout().lock())?;
    Ok(code)
}

/// Whether standard input is a pipe or a file whose bytes `si svm exec` sends. A terminal, `/dev/null` or a socket that a parent left open (a CI
/// runner, a service manager, a background shell) is not read: it may never end, and reading it to its end held the command before it sent anything.
fn stdin_is_data() -> bool {
    use std::os::fd::AsFd;
    use std::os::unix::fs::FileTypeExt;
    io::stdin()
        .as_fd()
        .try_clone_to_owned()
        .map(std::fs::File::from)
        .and_then(|file| file.metadata())
        .is_ok_and(|metadata| metadata.file_type().is_fifo() || metadata.file_type().is_file())
}

pub(super) fn execution_words(
    command: Option<&String>,
    program: &[String],
) -> Result<(&'static str, Vec<String>)> {
    match (command, program.is_empty()) {
        (Some(_), false) => Err(usage(
            "give either a program or -c, not both; run si svm exec --help",
        )),
        (None, true) => Err(usage(
            "a program is required; put it after -- or use -c; run si svm exec --help",
        )),
        (Some(script), true) => Ok(("/bin/bash", vec!["-c".into(), script.clone()])),
        (None, false) => Ok(("/usr/bin/env", program.to_vec())),
    }
}
