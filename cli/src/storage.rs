use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Storage, delete_json},
    json::{table, text, timestamp, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::io::{self, IsTerminal};

/// Runs one `si org storage` command and returns the process exit code.
pub(super) fn run(command: &Storage, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        Storage::Connect {
            endpoint,
            region,
            bucket,
            prefix,
            access_key_id,
            secret_key_stdin,
        } => {
            let secret_access_key = read_secret_key(*secret_key_stdin)?;
            let body = json!({
                "endpoint": endpoint,
                "region": region,
                "bucket": bucket,
                "prefix": prefix,
                "access_key_id": access_key_id,
                "secret_access_key": secret_access_key,
            });
            let row: Value = auth::checked(
                connection.send_json(Method::POST, "/storage/connections", &body)?,
                "run si org storage list",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                println!("{}", text(&row, "id"));
            }
        }
        Storage::List => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, "/storage/connections", vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a storage connection list")?;
                if rows.is_empty() {
                    eprintln!("no storage connections; run si org storage connect --help");
                } else {
                    table(
                        &["id", "endpoint", "bucket", "prefix", "status", "verified"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "id"),
                                    text(row, "endpoint"),
                                    text(row, "bucket"),
                                    text(row, "prefix"),
                                    text(row, "status"),
                                    row["verified_ms"]
                                        .as_i64()
                                        .map_or_else(|| "-".into(), timestamp),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Storage::Rotate {
            connection: id,
            access_key_id,
            secret_key_stdin,
        } => {
            let secret_access_key = read_secret_key(*secret_key_stdin)?;
            let body = json!({
                "access_key_id": access_key_id,
                "secret_access_key": secret_access_key,
            });
            let row: Value = auth::checked(
                connection.send_json(
                    Method::POST,
                    &format!("/storage/connections/{}/rotate", encode(id)),
                    &body,
                )?,
                "run si org storage list",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                eprintln!("rotated the key pair of connection {id}");
            }
        }
        Storage::Delete { connection: id } => {
            auth::checked(
                connection.send(
                    Method::DELETE,
                    &format!("/storage/connections/{}", encode(id)),
                    vec![],
                )?,
                "run si org storage list",
            )?;
            if json_output {
                write_json(&delete_json(id, None))?;
            } else {
                eprintln!("deleted storage connection {id}");
            }
        }
    }
    Ok(0)
}

/// The secret access key of a connect or rotate: standard input only, never a command-line argument.
fn read_secret_key(stdin_flag: bool) -> Result<String> {
    if !stdin_flag {
        return Err(usage(
            "give --secret-key-stdin and pipe the secret access key into standard input; it is never a command-line argument:\n  printf '%s' \"$SECRET\" | si org storage connect --secret-key-stdin ...",
        ));
    }
    if io::stdin().is_terminal() {
        return Err(usage(
            "standard input is a terminal; pipe the secret access key with --secret-key-stdin",
        ));
    }
    let secret = crate::read_stdin()?
        .trim_end_matches(&['\r', '\n'][..])
        .to_string();
    if secret.is_empty() {
        return Err(usage("the secret access key from standard input is empty"));
    }
    Ok(secret)
}
