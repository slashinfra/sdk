use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{SshKey, delete_json},
    environment::environment,
    json::{field, table, text, timestamp, write_json},
    read_stdin,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

/// Runs one `si org ssh-key` command and returns the process exit code.
pub(super) fn run(command: &SshKey, json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    match command {
        SshKey::Add { file, name } => {
            add(&connection, file.as_deref(), name.as_deref(), json_output)
        }
        SshKey::Ls => list(&connection, json_output),
        SshKey::Rm { key } => remove(&connection, key, json_output),
    }
}

fn add(
    connection: &Connection,
    file: Option<&str>,
    name: Option<&str>,
    json_output: bool,
) -> Result<u8> {
    let public_key = match file {
        Some("-") => read_stdin()?,
        Some(path) => read_key(Path::new(path))?,
        None => {
            let path = default_file()?;
            read_key(&path)?
        }
    };
    let mut body = json!({"public_key": public_key.trim()});
    if let Some(name) = name {
        field(&mut body, "name", json!(name));
    }
    let response = connection.send_json(Method::POST, "/ssh-keys", &body)?;
    let body: Value = auth::checked(response, "run si org ssh-key ls")?.body_json()?;
    if json_output {
        write_json(&body)?;
    } else {
        println!(
            "added {} {}",
            text(&body, "name"),
            text(&body, "fingerprint")
        );
    }
    Ok(0)
}

fn list(connection: &Connection, json_output: bool) -> Result<u8> {
    let body: Value = connection
        .checked(Method::GET, "/ssh-keys", vec![])?
        .body_json()?;
    if json_output {
        write_json(&body)?;
        return Ok(0);
    }
    let rows = body
        .as_array()
        .ok_or("the API did not return an SSH key list")?;
    if rows.is_empty() {
        eprintln!("no SSH keys; run si org ssh-key add");
        return Ok(0);
    }
    table(
        &["name", "type", "fingerprint", "added by", "added"],
        rows.iter()
            .map(|row| {
                vec![
                    text(row, "name"),
                    text(row, "type"),
                    text(row, "fingerprint"),
                    text(row, "added_by"),
                    timestamp(row["created_ms"].as_i64().unwrap_or(0)),
                ]
            })
            .collect(),
    )?;
    Ok(0)
}

/// The `ssh_keys` field of a create: `all`, or the ids of the keys that one name or id names; anything else goes to the API as it is.
pub(super) fn selection(connection: &Connection, values: &[String]) -> Result<Value> {
    if values.iter().any(|value| value == "all") {
        return Ok(json!("all"));
    }
    let body: Value = connection
        .checked(Method::GET, "/ssh-keys", vec![])?
        .body_json()?;
    let rows = body
        .as_array()
        .ok_or("the API did not return an SSH key list")?;
    let mut ids: Vec<String> = Vec::new();
    for value in values {
        let matching = rows
            .iter()
            .filter(|row| {
                ["id", "name"]
                    .iter()
                    .any(|field| text(row, field) == *value)
            })
            .collect::<Vec<_>>();
        let id = match matching.as_slice() {
            [row] => text(row, "id"),
            _ => value.clone(),
        };
        if !ids.contains(&id) {
            ids.push(id);
        }
    }
    Ok(json!(ids))
}

fn remove(connection: &Connection, key: &str, json_output: bool) -> Result<u8> {
    let body: Value = connection
        .checked(Method::GET, "/ssh-keys", vec![])?
        .body_json()?;
    let rows = body
        .as_array()
        .ok_or("the API did not return an SSH key list")?;
    let matching = rows
        .iter()
        .filter(|row| matches_key(row, key))
        .collect::<Vec<_>>();
    let row = match matching.as_slice() {
        [row] => *row,
        [] => return Err(format!("no SSH key matches \"{key}\"; run si org ssh-key ls").into()),
        several => {
            let fingerprints = several
                .iter()
                .map(|row| text(row, "fingerprint"))
                .collect::<Vec<_>>()
                .join(", ");
            return Err(format!(
                "{} SSH keys match \"{key}\"; remove one by fingerprint: {fingerprints}",
                several.len()
            )
            .into());
        }
    };
    let id = text(row, "id");
    connection.checked(
        Method::DELETE,
        &format!("/ssh-keys/{}", encode(&id)),
        vec![],
    )?;
    if json_output {
        write_json(&delete_json(&id, row.get("name").and_then(Value::as_str)))?;
    } else {
        eprintln!("deleted {}", text(row, "name"));
    }
    Ok(0)
}

/// A key is named by its id, its `SHA256:` fingerprint or its name.
fn matches_key(row: &Value, key: &str) -> bool {
    ["id", "fingerprint", "name"]
        .iter()
        .any(|field| text(row, field) == key)
}

fn default_file() -> Result<PathBuf> {
    let home = environment()?.home.clone().ok_or("HOME is not set")?;
    Ok(home.join(".ssh/id_ed25519.pub"))
}

fn read_key(path: &Path) -> Result<String> {
    std::fs::read_to_string(path)
        .map_err(|error| format!("cannot read {}: {error}", path.display()).into())
}
