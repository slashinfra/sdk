use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::Port,
    json::{table, write_json},
    usage_with_fix,
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si svm port` command and returns the process exit code.
pub(super) fn run(command: &Port, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Port::Forward { svm, ports, stdio } => {
            return crate::forward::run(svm.as_ref(), ports, json_output, *stdio, project);
        }
        Port::Ls { svm } => {
            let reference = connection.reference(svm.as_deref())?;
            let body: Value = connection
                .checked(
                    Method::GET,
                    &connection.scoped(&path(&reference, None)),
                    vec![],
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                let rows = body
                    .as_array()
                    .ok_or("the API did not return a port list")?;
                if rows.is_empty() {
                    eprintln!("no open ports; run si svm port open");
                } else {
                    table(
                        &["port", "access", "url"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    row["port"]
                                        .as_u64()
                                        .map_or_else(String::new, |port| port.to_string()),
                                    row.get("access")
                                        .and_then(Value::as_str)
                                        .unwrap_or("-")
                                        .into(),
                                    row.get("url").and_then(Value::as_str).unwrap_or("-").into(),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Port::Open {
            svm, port, public, ..
        } => {
            let (reference, port) = svm_and_port(&connection, svm.as_deref(), *port)?;
            let access = if *public { "public" } else { "authenticated" };
            let response = connection.send_json(
                Method::PUT,
                &connection.scoped(&path(&reference, Some(port))),
                &json!({ "access": access }),
            )?;
            let body: Value = auth::checked(response, "run si svm ls")?.body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!(
                    "{}",
                    body.get("url")
                        .and_then(Value::as_str)
                        .ok_or("the API did not return a URL")?
                );
                eprintln!("port {port}: {access}");
            }
        }
        Port::Close { svm, port } => {
            let (reference, port) = svm_and_port(&connection, svm.as_deref(), *port)?;
            connection.checked(
                Method::DELETE,
                &connection.scoped(&path(&reference, Some(port))),
                vec![],
            )?;
            if json_output {
                write_json(&json!({ "port": port }))?;
            } else {
                eprintln!("closed port {port} of SVM \"{reference}\"");
            }
        }
        Port::Url { svm, port, ttl } => {
            let (reference, port) = svm_and_port(&connection, svm.as_deref(), *port)?;
            let seconds =
                ttl_seconds(
                    ttl.as_deref()
                        .unwrap_or(if port == 6080 { "900" } else { "1h" }),
                )?;
            let body: Value = connection
                .checked_json(
                    Method::POST,
                    &connection.scoped(&format!("{}/url", path(&reference, Some(port)))),
                    &json!({ "ttl_s": seconds }),
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!(
                    "{}",
                    body.get("url")
                        .and_then(Value::as_str)
                        .ok_or("the API did not return a URL")?
                );
            }
        }
        Port::Rotate { svm, port } => {
            let (reference, port) = svm_and_port(&connection, svm.as_deref(), *port)?;
            let body: Value = connection
                .checked(
                    Method::POST,
                    &connection.scoped(&format!("{}/rotate", path(&reference, Some(port)))),
                    vec![],
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("rotated every link of port {port}");
            }
        }
    }
    Ok(0)
}

/// With a default SVM, `si svm port open 3000` gives only the port.
fn svm_and_port(
    connection: &Connection,
    svm: Option<&str>,
    port: Option<u16>,
) -> Result<(String, u16)> {
    let (svm, port) = match (svm, port) {
        (Some(svm), Some(port)) => (Some(svm), port),
        (Some(svm), None) => {
            let port = svm.parse::<u64>().map_err(|_| {
                usage_with_fix(
                    "give a port; run si svm port --help",
                    "give the port number, such as si svm port open web 3000.",
                )
            })?;
            let port = u16::try_from(port)
                .ok()
                .filter(|port| *port > 0)
                .ok_or_else(|| {
                    usage_with_fix(
                        "the port must be 1 to 65535; run si svm port --help",
                        "use a port number from 1 to 65535.",
                    )
                })?;
            (None, port)
        }
        (None, Some(port)) => (None, port),
        (None, None) => {
            return Err(usage_with_fix(
                "give a port; run si svm port --help",
                "give the port number, such as si svm port open web 3000.",
            ));
        }
    };
    Ok((connection.reference(svm)?, port))
}

fn path(svm: &str, port: Option<u16>) -> String {
    match port {
        Some(port) => format!("/svms/{}/ports/{port}", encode(svm)),
        None => format!("/svms/{}/ports", encode(svm)),
    }
}

/// Seconds from `3600`, `90s`, `30m`, `1h` or `7d`.
pub(super) fn ttl_seconds(value: &str) -> Result<u64> {
    duration_seconds(value, "--ttl")
}

/// Seconds from `3600`, `90s`, `30m`, `1h` or `7d`; `name` is the flag or word that the error names.
pub(super) fn duration_seconds(value: &str, name: &str) -> Result<u64> {
    let value = value.trim();
    let (number, factor) = match value.as_bytes().last() {
        Some(b's') => (&value[..value.len() - 1], 1),
        Some(b'm') => (&value[..value.len() - 1], 60),
        Some(b'h') => (&value[..value.len() - 1], 3600),
        Some(b'd') => (&value[..value.len() - 1], 86_400),
        Some(character) if character.is_ascii_digit() => (value, 1),
        _ => {
            return Err(usage_with_fix(
                format!("{name} must be seconds or a number with s, m, h or d; for example 1h"),
                "use a duration such as 30m, 1h or 7d.",
            ));
        }
    };
    let number: u64 = number.parse().map_err(|_| {
        usage_with_fix(
            format!("{name} must be seconds or a number with s, m, h or d; for example 1h"),
            "use a duration such as 30m, 1h or 7d.",
        )
    })?;
    if number == 0 {
        return Err(usage_with_fix(
            format!("{name} must be longer than zero"),
            "use a duration longer than zero.",
        ));
    }
    number
        .checked_mul(factor)
        .ok_or_else(|| usage_with_fix(format!("{name} is too long"), "use a shorter duration."))
}
