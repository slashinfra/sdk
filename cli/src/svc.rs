use crate::{
    Result,
    client::{Connection, exit_code, query},
    commands::Service,
};
use reqwest::Method;
use std::io::Write;

/// Runs `si svm svc`: the same commands as `si exec <svm> -- svc ...`, with the output and the exit code of the guest's supervisor.
pub(super) fn run(
    svm: Option<&str>,
    command: &Service,
    _json: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::svm(svm, project)?;
    let words = words(command);
    let mut response = connection.checked(
        Method::POST,
        &format!("/usr/bin/svc?{}", query(&words, None, None, &[])),
        vec![],
    )?;
    let code = exit_code(&response, true)?;
    let mut output = std::io::stdout().lock();
    std::io::copy(&mut response, &mut output)?;
    output.flush()?;
    Ok(code)
}

/// The arguments of the guest's `svc`. The guest parses them, so a disagreement between the two is an error of the SVM, not of the CLI.
fn words(command: &Service) -> Vec<String> {
    match command {
        Service::Add {
            name,
            port,
            needs,
            dir,
            env,
            program,
        } => {
            let mut words = vec!["add".into(), name.clone()];
            if let Some(port) = port {
                words.extend(["--port".into(), port.to_string()]);
            }
            if let Some(needs) = needs {
                words.extend(["--needs".into(), needs.clone()]);
            }
            if let Some(dir) = dir {
                words.extend(["--dir".into(), dir.clone()]);
            }
            for variable in env {
                words.extend(["--env".into(), variable.clone()]);
            }
            words.push("--".into());
            words.extend(program.clone());
            words
        }
        Service::Ls => vec!["ls".into()],
        Service::Start { name } => vec!["start".into(), name.clone()],
        Service::Stop { name } => vec!["stop".into(), name.clone()],
        Service::Restart { name } => vec!["restart".into(), name.clone()],
        Service::Rm { name } => vec!["rm".into(), name.clone()],
        Service::Logs { name, follow } => {
            let mut words = vec!["logs".into(), name.clone()];
            if *follow {
                words.push("-f".into());
            }
            words
        }
    }
}
