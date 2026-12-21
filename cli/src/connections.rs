use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{ConnectionCommand, delete_json},
    json::{table, text, timestamp, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::{
    io::{self, IsTerminal},
    time::{Duration, Instant},
};

/// Runs one `si org connection` command and returns the process exit code.
pub(super) fn run(command: &ConnectionCommand, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        ConnectionCommand::Add {
            provider,
            host,
            username,
            token_stdin,
            role_arn,
            key_file,
        } => {
            let registry_flags = host.is_some()
                || username.is_some()
                || *token_stdin
                || role_arn.is_some()
                || key_file.is_some();
            if provider == "registry" {
                let body = registry_body(
                    host.as_deref(),
                    username.as_deref(),
                    *token_stdin,
                    role_arn.as_deref(),
                    key_file.as_deref(),
                )?;
                let created: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si org connection ls",
                )?
                .body_json()?;
                if json_output {
                    write_json(&created)?;
                } else {
                    println!(
                        "connected {} {} ({})",
                        text(&created, "provider"),
                        text(&created, "account"),
                        text(&created, "id")
                    );
                }
            } else {
                if registry_flags {
                    return Err(usage(
                        "registry flags need the registry provider; run si org connection add registry --help",
                    ));
                }
                let body: Value = auth::checked(
                    connection.send_json(
                        Method::POST,
                        "/connections",
                        &json!({ "provider": provider }),
                    )?,
                    "run si org connection add --help",
                )?
                .body_json()?;
                let url = body
                    .get("authorize_url")
                    .and_then(Value::as_str)
                    .ok_or("the API did not return an authorize URL")?;
                if json_output {
                    write_json(&body)?;
                } else {
                    println!("{url}");
                    auth::open_browser(url)?;
                    let id = body
                        .get("id")
                        .and_then(Value::as_str)
                        .ok_or("the API did not return a connection id")?;
                    eprintln!("waiting for the approval in the browser");
                    let connected = wait_for(&connection, id, provider)?;
                    println!(
                        "connected {} {} ({})",
                        text(&connected, "provider"),
                        text(&connected, "account"),
                        text(&connected, "id")
                    );
                }
            }
        }
        ConnectionCommand::Ls => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, "/connections", vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a connection list")?;
                if rows.is_empty() {
                    eprintln!("no connections; run si org connection add github");
                } else {
                    table(
                        &["id", "provider", "account", "status", "created"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "id"),
                                    text(row, "provider"),
                                    text(row, "account"),
                                    text(row, "status"),
                                    timestamp(row["created_ms"].as_i64().unwrap_or(0)),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        ConnectionCommand::Rm { connection: id } => {
            auth::checked(
                connection.send(
                    Method::DELETE,
                    &format!("/connections/{}", encode(id)),
                    vec![],
                )?,
                "run si org connection ls",
            )?;
            if json_output {
                write_json(&delete_json(id, None))?;
            } else {
                eprintln!("deleted connection {id}");
            }
        }
    }
    Ok(0)
}

fn registry_body(
    host: Option<&str>,
    username: Option<&str>,
    token_stdin: bool,
    role_arn: Option<&str>,
    key_file: Option<&str>,
) -> Result<Value> {
    let host = host.ok_or_else(|| {
        usage("add --host with registry; run si org connection add registry --help")
    })?;
    if let Some(username) =
        username.filter(|_| token_stdin && role_arn.is_none() && key_file.is_none())
    {
        let token = read_secret(
            "pipe the registry token into standard input; it is never a command-line argument:\n  printf '%s' \"$TOKEN\" | si org connection add registry --host ghcr.io --username octo --token-stdin",
        )?;
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "basic",
            "username": username,
            "token": token,
        }));
    }
    if let Some(role_arn) =
        role_arn.filter(|_| username.is_none() && !token_stdin && key_file.is_none())
    {
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "ecr",
            "role_arn": role_arn,
        }));
    }
    if let Some(key_file) =
        key_file.filter(|_| username.is_none() && !token_stdin && role_arn.is_none())
    {
        let key = if key_file == "-" {
            read_secret("pipe the service-account JSON key into standard input")?
        } else {
            let text = std::fs::read_to_string(key_file)?;
            let key = text.trim().to_owned();
            if key.is_empty() {
                return Err(usage("the service-account JSON key file is empty"));
            }
            key
        };
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "gcp",
            "key": key,
        }));
    }
    Err(usage(
        "give --username with --token-stdin, --role-arn, or --key-file; run si org connection add registry --help",
    ))
}

fn read_secret(prompt: &str) -> Result<String> {
    if io::stdin().is_terminal() {
        return Err(usage(prompt));
    }
    let value = crate::read_stdin()?
        .trim_end_matches(&['\r', '\n'][..])
        .to_owned();
    if value.is_empty() {
        return Err(usage("the secret from standard input is empty"));
    }
    Ok(value)
}

/// How long a started flow can finish: the life of its signed state.
const FLOW_LIFE: Duration = Duration::from_secs(600);
/// The pause between two reads of a pending connection.
const POLL_INTERVAL: Duration = Duration::from_secs(2);

/// Polls `GET /connections/:id` until the callback stored the connection (404 until then) or the state expired.
fn wait_for(connection: &Connection, id: &str, provider: &str) -> Result<Value> {
    let deadline = Instant::now() + FLOW_LIFE;
    let path = format!("/connections/{}", encode(id));
    loop {
        let response = connection.send(Method::GET, &path, vec![])?;
        if response.status() != reqwest::StatusCode::NOT_FOUND {
            return auth::checked(response, "run si org connection ls")?.body_json();
        }
        if Instant::now() >= deadline {
            return Err(format!(
                "the {provider} approval did not finish within 10 minutes; run si org connection add {provider}"
            )
            .into());
        }
        std::thread::sleep(POLL_INTERVAL);
    }
}

/// The id of the GitHub connection that `reference` names: a `conn_` id, the account login, or empty for the only active one.
pub(crate) fn github_connection(connection: &Connection, reference: &str) -> Result<String> {
    let rows: Value = auth::checked(
        connection.send(Method::GET, "/connections", vec![])?,
        "run si login",
    )?
    .body_json()?;
    let github: Vec<&Value> = rows
        .as_array()
        .ok_or("the API did not return a connection list")?
        .iter()
        .filter(|row| text(row, "provider") == "github")
        .collect();
    if !reference.is_empty() {
        return github
            .iter()
            .find(|row| text(row, "id") == reference || text(row, "account") == reference)
            .map(|row| text(row, "id"))
            .ok_or_else(|| {
                format!("no GitHub connection \"{reference}\"; run si org connection ls").into()
            });
    }
    let active: Vec<&&Value> = github
        .iter()
        .filter(|row| text(row, "status") == "active")
        .collect();
    match active.as_slice() {
        [] => Err("no GitHub connection; run si org connection add github".into()),
        [only] => Ok(text(only, "id")),
        several => Err(usage(format!(
            "several GitHub connections ({}); name one with --github ACCOUNT",
            several
                .iter()
                .map(|row| text(row, "account"))
                .collect::<Vec<_>>()
                .join(", ")
        ))),
    }
}

/// The account of a GitHub connection id, for display; the id itself when the list no longer has it.
pub(crate) fn github_account(connection: &Connection, id: &str) -> Result<String> {
    let rows: Value = auth::checked(
        connection.send(Method::GET, "/connections", vec![])?,
        "run si login",
    )?
    .body_json()?;
    Ok(rows
        .as_array()
        .and_then(|rows| rows.iter().find(|row| text(row, "id") == id))
        .map_or_else(|| id.to_owned(), |row| text(row, "account")))
}
