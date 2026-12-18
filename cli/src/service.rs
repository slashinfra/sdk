use crate::{
    Result,
    client::{Connection, exit_code, query},
    commands::Service,
    svm::svm_and_value,
};
use reqwest::Method;
use std::io::Write;

/// Runs `si svm service`: the same commands as `si exec <svm> -- svc ...`, with the output and the exit code of the guest's supervisor.
pub(super) fn run(
    leading_svm: Option<&str>,
    command: &Service,
    _json: bool,
    project: Option<&str>,
) -> Result<u8> {
    let (svm, words) = resolve(leading_svm, command)?;
    let connection = Connection::svm(svm, project)?;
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

fn resolve<'a>(
    leading_svm: Option<&'a str>,
    command: &'a Service,
) -> Result<(Option<&'a str>, Vec<String>)> {
    match command {
        Service::Add {
            svm,
            name,
            port,
            needs,
            dir,
            env,
            program,
        } => {
            let (inline_svm, name) = svm_and_value(
                svm.as_ref(),
                name.as_ref(),
                "give a service name",
                "run si svm service ls",
            )?;
            let svm = place(leading_svm, inline_svm, "service")?;
            let mut words = vec!["add".into(), name.to_owned()];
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
            Ok((svm, words))
        }
        Service::Ls { svm } => Ok((
            place(leading_svm, svm.as_deref(), "service")?,
            vec!["ls".into()],
        )),
        Service::Start { svm, name } => named(leading_svm, svm.as_ref(), name.as_ref(), "start"),
        Service::Stop { svm, name } => named(leading_svm, svm.as_ref(), name.as_ref(), "stop"),
        Service::Restart { svm, name } => {
            named(leading_svm, svm.as_ref(), name.as_ref(), "restart")
        }
        Service::Rm { svm, name } => named(leading_svm, svm.as_ref(), name.as_ref(), "rm"),
        Service::Logs { svm, name, follow } => {
            let (svm, mut words) = named(leading_svm, svm.as_ref(), name.as_ref(), "logs")?;
            if *follow {
                words.push("-f".into());
            }
            Ok((svm, words))
        }
    }
}

fn named<'a>(
    leading_svm: Option<&'a str>,
    svm: Option<&'a String>,
    name: Option<&'a String>,
    verb: &str,
) -> Result<(Option<&'a str>, Vec<String>)> {
    let (inline_svm, name) =
        svm_and_value(svm, name, "give a service name", "run si svm service ls")?;
    let svm = place(leading_svm, inline_svm, "service")?;
    Ok((svm, vec![verb.to_owned(), name.to_owned()]))
}

pub(super) fn place<'a>(
    leading: Option<&'a str>,
    inline: Option<&'a str>,
    command: &str,
) -> Result<Option<&'a str>> {
    match (leading, inline) {
        (Some(leading), Some(inline)) => Err(crate::refusal(
            "invalid_arguments",
            format!(
                "The SVM is named twice: \"{leading}\" before the verb and \"{inline}\" after it."
            ),
            "Name the SVM once, after the verb.",
            Some(format!("si svm {command} <verb> <SVM> ...")),
        )),
        (Some(svm), None) | (None, Some(svm)) => Ok(Some(svm)),
        (None, None) => Ok(None),
    }
}
