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
use std::time::{Duration, Instant};

/// Runs one `si org connection` command and returns the process exit code.
pub(super) fn run(command: &ConnectionCommand, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        ConnectionCommand::Add { provider } => {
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
