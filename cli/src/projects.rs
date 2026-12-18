use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Project, delete_json, reference_name},
    json::{table, text, timestamp, write_json},
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si org project` command and returns the process exit code.
pub(super) fn run(command: &Project, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        Project::Create { name } => {
            let project: Value = auth::checked(
                connection.send_json(Method::POST, "/projects", &json!({ "name": name }))?,
                "run si org project ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&project)?;
            } else {
                println!("{}", text(&project, "name"));
            }
        }
        Project::Rules { project: name, set } => {
            let path = format!("/projects/{}/access-rules", encode(name));
            let rules: Value = match set {
                Some(file) => {
                    let body = read_rules(file)?;
                    auth::checked(
                        connection.send_json(Method::PUT, &path, &body)?,
                        "run si org project ls",
                    )?
                    .body_json()?
                }
                None => auth::checked(
                    connection.send(Method::GET, &path, vec![])?,
                    "run si org project ls",
                )?
                .body_json()?,
            };
            println!("{}", serde_json::to_string_pretty(&rules)?);
        }
        Project::Ls => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, "/projects", vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a project list")?;
                table(
                    &["id", "name", "created"],
                    rows.iter().map(project_row).collect(),
                )?;
            }
        }
        Project::Get { project } => {
            let row: Value = auth::checked(
                connection.send(
                    Method::GET,
                    &format!("/projects/{}", encode(project)),
                    vec![],
                )?,
                "run si org project ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                table(&["id", "name", "created"], vec![project_row(&row)])?;
            }
        }
        Project::Rename { project, name } => {
            let row: Value = auth::checked(
                connection.send_json(
                    Method::PATCH,
                    &format!("/projects/{}", encode(project)),
                    &json!({ "name": name }),
                )?,
                "run si org project ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                println!("{}", text(&row, "name"));
            }
        }
        Project::Rm { project } => {
            auth::checked(
                connection.send(
                    Method::DELETE,
                    &format!("/projects/{}", encode(project)),
                    vec![],
                )?,
                "run si org project ls",
            )?;
            if json_output {
                write_json(&delete_json(project, reference_name("proj_", project)))?;
            } else {
                eprintln!("deleted project {project}");
            }
        }
    }
    Ok(0)
}

fn project_row(row: &Value) -> Vec<String> {
    vec![
        text(row, "id"),
        text(row, "name"),
        timestamp(row["created_ms"].as_i64().unwrap_or(0)),
    ]
}

/// The access rules of `si org project rules --set`: a file, or standard input for `-`.
fn read_rules(file: &str) -> Result<Value> {
    let source = if file == "-" {
        crate::read_stdin()?
    } else {
        std::fs::read_to_string(file).map_err(|error| format!("cannot read {file}: {error}"))?
    };
    serde_json::from_str(&source).map_err(|error| format!("{file} is not JSON: {error}").into())
}
