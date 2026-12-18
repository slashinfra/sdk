use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Db, confirm_delete, delete_json},
    json::{table, text, timestamp, write_json},
    snapshots::stored_size,
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si org db` command and returns the process exit code.
pub(super) fn run(command: &Db, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Db::Create { name, size, pool } => {
            let mut body = json!({ "name": name });
            if let Some(object) = body.as_object_mut() {
                let optional = [
                    ("size", size.map(|size| json!(size))),
                    ("pool", pool.as_ref().map(|pool| json!(pool))),
                    ("project", project.map(|project| json!(project))),
                ];
                for (key, value) in optional {
                    if let Some(value) = value {
                        object.insert(key.to_owned(), value);
                    }
                }
            }
            let database: Value = auth::checked(
                connection.send_json(Method::POST, "/databases", &body)?,
                "run si org db ls",
            )?
            .body_json()?;
            print_database(&database, json_output)
        }
        Db::Ls => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped("/databases"), vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a database list")?;
                if rows.is_empty() {
                    eprintln!("no databases; run si org db create <name>");
                } else {
                    table(
                        &["name", "id", "branches", "user"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "name"),
                                    text(row, "id"),
                                    joined(row, "branches"),
                                    text(&row["connection"], "user"),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
            Ok(0)
        }
        Db::Get { name } => {
            let database: Value = auth::checked(
                connection.send(
                    Method::GET,
                    &connection.scoped(&format!("/databases/{}", encode(name))),
                    vec![],
                )?,
                "run si org db ls",
            )?
            .body_json()?;
            print_database(&database, json_output)
        }
        Db::Rm { name, branch, yes } => {
            if let Some(branch) = branch {
                if !confirm_delete(
                    *yes,
                    &format!("Delete branch {branch} of database {name}? [y/N]"),
                )? {
                    return Ok(1);
                }
                let id = if json_output {
                    branch_id(&connection, name, branch).unwrap_or_else(|| branch.clone())
                } else {
                    branch.clone()
                };
                auth::checked(
                    connection.send(
                        Method::DELETE,
                        &connection.scoped(&format!(
                            "/databases/{}/branches/{}",
                            encode(name),
                            encode(branch)
                        )),
                        vec![],
                    )?,
                    "run si org db ls",
                )?;
                if json_output {
                    write_json(&delete_json(&id, Some(branch)))?;
                } else {
                    eprintln!("deleted branch {branch}");
                }
                return Ok(0);
            }
            auth::checked(
                connection.send(
                    Method::DELETE,
                    &connection.scoped(&format!("/databases/{}", encode(name))),
                    vec![],
                )?,
                "run si org db ls",
            )?;
            if json_output {
                write_json(&delete_json(name, Some(name)))?;
            } else {
                eprintln!("deleted database {name}");
            }
            Ok(0)
        }
        Db::Branch {
            database,
            name,
            from,
            snapshot,
        } => {
            let mut body = json!({ "name": name });
            if let Some(object) = body.as_object_mut() {
                if let Some(from) = from {
                    object.insert("from".to_owned(), json!(from));
                }
                if let Some(snapshot) = snapshot {
                    object.insert("snapshot".to_owned(), json!(snapshot));
                }
            }
            let branch: Value = auth::checked(
                connection.send_json(
                    Method::POST,
                    &connection.scoped(&format!("/databases/{}/branches", encode(database))),
                    &body,
                )?,
                "run si org db ls",
            )?
            .body_json()?;
            print_database(&branch, json_output)
        }
        Db::Backup {
            database,
            cron,
            keep,
        } => match (cron, keep) {
            (Some(cron), Some(keep)) => {
                let schedule: Value = auth::checked(
                    connection.send_json(
                        Method::POST,
                        &connection.scoped(&format!("/databases/{}/backups", encode(database))),
                        &json!({ "cron": cron, "keep": keep }),
                    )?,
                    "run si org db ls",
                )?
                .body_json()?;
                if json_output {
                    write_json(&schedule)?;
                } else {
                    println!("{}", text(&schedule, "name"));
                }
                Ok(0)
            }
            (None, None) => {
                let rows: Value = auth::checked(
                    connection.send(
                        Method::GET,
                        &connection.scoped(&format!("/databases/{}/backups", encode(database))),
                        vec![],
                    )?,
                    "run si org db ls",
                )?
                .body_json()?;
                if json_output {
                    write_json(&rows)?;
                } else {
                    let rows = rows
                        .as_array()
                        .ok_or("the API did not return a backup list")?;
                    if rows.is_empty() {
                        eprintln!(
                            "no backups; run si org db backup {database} --cron '0 3 * * *' --keep 7"
                        );
                    } else {
                        table(
                            &["id", "name", "state", "stored", "created"],
                            rows.iter()
                                .map(|row| {
                                    vec![
                                        text(row, "id"),
                                        text(row, "name"),
                                        text(row, "state"),
                                        stored_size(row),
                                        timestamp(row["created_ms"].as_i64().unwrap_or(0)),
                                    ]
                                })
                                .collect(),
                        )?;
                    }
                }
                Ok(0)
            }
            _ => Err(usage(
                "give both --cron and --keep, or neither; run si org db backup --help",
            )),
        },
        Db::Password { database, branch } => {
            let branch = branch.as_deref().unwrap_or("main");
            let body: Value = auth::checked(
                connection.send(
                    Method::POST,
                    &connection.scoped(&format!(
                        "/databases/{}/branches/{}/password",
                        encode(database),
                        encode(branch)
                    )),
                    vec![],
                )?,
                "run si org db ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                let password = body
                    .get("connection")
                    .map_or_else(|| "-".into(), |connection| text(connection, "password"));
                println!("{password}");
            }
            Ok(0)
        }
    }
}

/// The machine id of one branch, found by its `si.db` and `si.branch` labels; the branch name when unavailable.
fn branch_id(connection: &Connection, database: &str, branch: &str) -> Option<String> {
    let labels = [format!("si.db={database}"), format!("si.branch={branch}")];
    let rows = crate::client::svm_rows(connection, &labels).ok()?;
    let expected = format!("db-{database}-{branch}");
    let matched = rows.iter().find(|row| {
        row.get("name").and_then(Value::as_str) == Some(expected.as_str())
            || row
                .get("labels")
                .and_then(Value::as_object)
                .is_some_and(|labels| {
                    labels.get("si.db").and_then(Value::as_str) == Some(database)
                        && labels.get("si.branch").and_then(Value::as_str) == Some(branch)
                })
    });
    let row = match matched {
        Some(row) => row,
        None if rows.len() == 1 => rows.first()?,
        None => return None,
    };
    row.get("id").and_then(Value::as_str).map(str::to_owned)
}

/// One database or branch as a block; the password line appears only in the answer that carries it.
fn print_database(database: &Value, json_output: bool) -> Result<u8> {
    if json_output {
        write_json(database)?;
        return Ok(0);
    }
    println!("id:          {}", text(database, "id"));
    println!("name:        {}", text(database, "name"));
    if let Some(parent) = database.get("database").and_then(Value::as_str) {
        println!("database:    {parent}");
    }
    println!("branches:    {}", joined(database, "branches"));
    let connection = &database["connection"];
    println!("user:        {}", text(connection, "user"));
    if let Some(password) = connection.get("password").and_then(Value::as_str) {
        println!("password:    {password}");
    }
    println!("wss:         {}", text(connection, "wss"));
    println!("forward:     {}", text(connection, "forward"));
    println!("rpo:         {}", text(database, "rpo"));
    Ok(0)
}

/// A JSON string array such as `branches`, as a comma-separated list.
fn joined(row: &Value, field: &str) -> String {
    let values: Vec<&str> = row
        .get(field)
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |items| {
            items.iter().filter_map(Value::as_str).collect()
        });
    if values.is_empty() {
        "-".into()
    } else {
        values.join(",")
    }
}
