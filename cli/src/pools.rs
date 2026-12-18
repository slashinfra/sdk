use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Pool, delete_json, reference_name},
    json::{field, table, text, write_json},
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si org pool` command and returns the process exit code.
pub(super) fn run(command: &Pool, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        Pool::Create {
            name,
            region,
            storage,
            max_machines,
            max_nodes,
        } => {
            let mut body = json!({ "name": name, "region": region, "storage": storage });
            if let Some(max_machines) = max_machines {
                field(&mut body, "max_machines", json!(max_machines));
            }
            if let Some(max_nodes) = max_nodes {
                field(&mut body, "max_nodes", json!(max_nodes));
            }
            let pool: Value = auth::checked(
                connection.send_json(Method::POST, "/pools", &body)?,
                "run si org pool list",
            )?
            .body_json()?;
            if json_output {
                write_json(&pool)?;
            } else {
                println!("{}", text(&pool, "name"));
            }
        }
        Pool::List => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, "/pools", vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                table(
                    &[
                        "name", "id", "region", "storage", "state", "nodes", "machines",
                    ],
                    rows.as_array()
                        .ok_or("the API did not return a pool list")?
                        .iter()
                        .map(|row| {
                            vec![
                                text(row, "name"),
                                text(row, "id"),
                                text(row, "region"),
                                text(row, "storage"),
                                text(row, "state"),
                                row["nodes"].as_u64().unwrap_or(0).to_string(),
                                row["machines"].as_u64().unwrap_or(0).to_string(),
                            ]
                        })
                        .collect(),
                )?;
            }
        }
        Pool::Delete { pool } => {
            auth::checked(
                connection.send(Method::DELETE, &format!("/pools/{}", encode(pool)), vec![])?,
                "run si org pool list",
            )?;
            if json_output {
                write_json(&delete_json(pool, reference_name("pool_", pool)))?;
            } else {
                eprintln!("deleted pool {pool}");
            }
        }
    }
    Ok(0)
}
