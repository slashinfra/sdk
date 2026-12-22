use crate::{
    Result,
    client::{Connection, exit_code, query},
    commands::Service,
    guest::{self},
    json::{table, text, write_json},
    svm::svm_and_value,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::io::Write;

const SERVICE_PATH: &str = "/usr/bin/svc";

enum Action {
    List,
    Get(String),
    Mutate { words: Vec<String>, name: String },
    Remove { name: String },
    Logs(Vec<String>),
}

/// Runs `si svm service`: the same commands as `si svm exec <svm> -- svc ...`, with the output and the exit code of the guest's supervisor.
pub(super) fn run(
    leading_svm: Option<&str>,
    command: &Service,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let (svm, action) = resolve(leading_svm, command)?;
    let (connection, svm_id) = Connection::svm_target(svm, project)?;
    match action {
        Action::List => {
            let (code, output) = guest::run(&connection, SERVICE_PATH, &words(&["ls", "--json"]))?;
            if code != 0 {
                print!("{output}");
                return Ok(code);
            }
            let rows: Value = serde_json::from_str(&output)?;
            if json_output {
                write_json(&rows)?;
            } else {
                let Some(rows) = rows.as_array() else {
                    return Err("the SVM did not return a service list".into());
                };
                table(
                    &["name", "state", "pid", "restarts", "port"],
                    rows.iter().map(service_row).collect(),
                )?;
            }
            Ok(0)
        }
        Action::Get(name) => get_service(&connection, &name, json_output),
        Action::Mutate { words, name } => {
            let (code, output) = guest::run(&connection, SERVICE_PATH, &words)?;
            if code != 0 {
                print!("{output}");
                return Ok(code);
            }
            if json_output {
                get_service(&connection, &name, true)
            } else {
                print!("{output}");
                Ok(0)
            }
        }
        Action::Remove { name } => {
            let (code, output) = guest::run(&connection, SERVICE_PATH, &words(&["rm", &name]))?;
            if code != 0 {
                print!("{output}");
                return Ok(code);
            }
            if json_output {
                write_json(&json!({"id": svm_id, "name": name, "deleted": true}))?;
            } else {
                print!("{output}");
            }
            Ok(0)
        }
        Action::Logs(words) => {
            let mut response = connection.checked(
                Method::POST,
                &format!("{SERVICE_PATH}?{}", query(&words, None, None, &[])),
                vec![],
            )?;
            let code = exit_code(&response, true)?;
            let mut output = std::io::stdout().lock();
            std::io::copy(&mut response, &mut output)?;
            output.flush()?;
            Ok(code)
        }
    }
}

fn get_service(connection: &Connection, name: &str, json_output: bool) -> Result<u8> {
    let (code, output) = guest::run(connection, SERVICE_PATH, &words(&["get", name, "--json"]))?;
    if code != 0 {
        print!("{output}");
        return Ok(code);
    }
    let record: Value = serde_json::from_str(&output)?;
    if json_output {
        write_json(&record)?;
    } else {
        table(
            &["name", "state", "pid", "restarts", "port"],
            vec![service_row(&record)],
        )?;
    }
    Ok(0)
}

fn service_row(row: &Value) -> Vec<String> {
    vec![
        text(row, "name"),
        text(row, "state"),
        row.get("pid")
            .and_then(Value::as_i64)
            .map_or_else(|| "-".into(), |pid| pid.to_string()),
        row.get("restarts")
            .and_then(Value::as_u64)
            .map_or_else(|| "-".into(), |restarts| restarts.to_string()),
        row.get("port")
            .and_then(Value::as_u64)
            .map_or_else(|| "-".into(), |port| port.to_string()),
    ]
}

fn resolve<'a>(
    leading_svm: Option<&'a str>,
    command: &'a Service,
) -> Result<(Option<&'a str>, Action)> {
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
                svm.as_deref(),
                name.as_deref(),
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
            Ok((
                svm,
                Action::Mutate {
                    words,
                    name: name.to_owned(),
                },
            ))
        }
        Service::Ls { svm } => Ok((place(leading_svm, svm.as_deref(), "service")?, Action::List)),
        Service::Get { svm, name } => {
            let (svm, name) = named(leading_svm, svm.as_deref(), name.as_deref())?;
            Ok((svm, Action::Get(name.to_owned())))
        }
        Service::Start { svm, name } => {
            mutate(leading_svm, svm.as_deref(), name.as_deref(), "start")
        }
        Service::Stop { svm, name } => mutate(leading_svm, svm.as_deref(), name.as_deref(), "stop"),
        Service::Restart { svm, name } => {
            mutate(leading_svm, svm.as_deref(), name.as_deref(), "restart")
        }
        Service::Rm { svm, name } => {
            let (svm, name) = named(leading_svm, svm.as_deref(), name.as_deref())?;
            Ok((
                svm,
                Action::Remove {
                    name: name.to_owned(),
                },
            ))
        }
        Service::Logs { svm, name, follow } => {
            let (svm, name) = named(leading_svm, svm.as_deref(), name.as_deref())?;
            let mut command = words(&["logs", name]);
            if *follow {
                command.push("-f".into());
            }
            Ok((svm, Action::Logs(command)))
        }
    }
}

fn mutate<'a>(
    leading_svm: Option<&'a str>,
    svm: Option<&'a str>,
    name: Option<&'a str>,
    verb: &str,
) -> Result<(Option<&'a str>, Action)> {
    let (svm, name) = named(leading_svm, svm, name)?;
    Ok((
        svm,
        Action::Mutate {
            words: words(&[verb, name]),
            name: name.to_owned(),
        },
    ))
}

fn named<'a>(
    leading_svm: Option<&'a str>,
    svm: Option<&'a str>,
    name: Option<&'a str>,
) -> Result<(Option<&'a str>, &'a str)> {
    let (inline_svm, name) =
        svm_and_value(svm, name, "give a service name", "run si svm service ls")?;
    Ok((place(leading_svm, inline_svm, "service")?, name))
}

fn words(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| (*value).to_owned()).collect()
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
            Some(without_leading_svm(command, leading)),
        )),
        (Some(svm), None) | (None, Some(svm)) => Ok(Some(svm)),
        (None, None) => Ok(None),
    }
}

/// The command line as typed, without the SVM that stood before the verb.
fn without_leading_svm(command: &str, leading: &str) -> String {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let position = words
        .windows(2)
        .position(|pair| matches!(pair, [first, second] if first == command && second == leading));
    let kept = words
        .iter()
        .enumerate()
        .filter(|(index, _)| position.is_none_or(|position| *index != position + 1))
        .map(|(_, word)| word.as_str())
        .collect::<Vec<_>>();
    format!("si {}", kept.join(" "))
}
