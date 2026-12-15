use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::Node,
    json::{table, text, timestamp, write_json},
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si org node` command and returns the process exit code.
pub(super) fn run(command: &Node, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        Node::Token { pool, ttl } => {
            let body = match ttl {
                Some(ttl) => json!({ "ttl_s": crate::ports::ttl_seconds(ttl)? }),
                None => json!({}),
            };
            let answer: Value = auth::checked(
                connection.send_json(
                    Method::POST,
                    &format!("/pools/{}/tokens", encode(pool)),
                    &body,
                )?,
                "run si org pool list",
            )?
            .body_json()?;
            if json_output {
                write_json(&answer)?;
            } else {
                println!("{}", text(&answer, "install_command"));
                eprintln!(
                    "the token is shown once; it expires {}",
                    timestamp(
                        answer
                            .get("expires_ms")
                            .and_then(Value::as_i64)
                            .unwrap_or(0)
                    )
                );
            }
        }
        Node::List => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, "/nodes", vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a node list")?;
                if rows.is_empty() {
                    eprintln!("no nodes; run si org node token <pool> and install the node");
                } else {
                    table(
                        &["name", "pool", "status", "version", "machines", "heartbeat"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "name"),
                                    text(row, "pool"),
                                    text(row, "status"),
                                    text(row, "version"),
                                    row["machines"].as_u64().unwrap_or(0).to_string(),
                                    timestamp(row["last_heartbeat_ms"].as_i64().unwrap_or(0)),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Node::Drain { node } => {
            let body: Value = auth::checked(
                connection.send(
                    Method::POST,
                    &format!("/nodes/{}/drain", encode(node)),
                    vec![],
                )?,
                "run si org node list",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("{} is {}", text(&body, "name"), text(&body, "status"));
            }
        }
        Node::Revoke { node, reason } => {
            let body: Value = auth::checked(
                connection.send_json(
                    Method::POST,
                    &format!("/nodes/{}/revoke", encode(node)),
                    &json!({ "reason": reason }),
                )?,
                "run si org node list",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("{} is {}", text(&body, "name"), text(&body, "status"));
            }
        }
    }
    Ok(0)
}
