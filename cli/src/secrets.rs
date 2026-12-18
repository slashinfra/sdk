use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Secret, delete_json, reference_name},
    json::{field, table, text, timestamp, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::io::{self, IsTerminal};

/// Runs one `si org secret` command and returns the process exit code.
pub(super) fn run(command: &Secret, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Secret::Ls => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped("/secrets"), vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a secret list")?;
                if rows.is_empty() {
                    eprintln!("no secrets; run si org secret create <name>");
                } else {
                    table(
                        &["id", "name", "version", "updated", "description"],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "id"),
                                    text(row, "name"),
                                    row["version"].as_i64().unwrap_or(0).to_string(),
                                    timestamp(row["updated_ms"].as_i64().unwrap_or(0)),
                                    text(row, "description"),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Secret::Create { name, description } => {
            let value = read_value()?;
            let mut body = json!({ "name": name, "value": value });
            if let Some(project) = project {
                field(&mut body, "project", json!(project));
            }
            if let Some(description) = description {
                field(&mut body, "description", json!(description));
            }
            let secret: Value = auth::checked(
                connection.send_json(Method::POST, "/secrets", &body)?,
                "run si org secret ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&secret)?;
            } else {
                println!("{}", text(&secret, "name"));
            }
        }
        Secret::Describe {
            secret,
            text: description,
        } => {
            let body = json!({ "description": description });
            let described: Value = auth::checked(
                connection.send_json(Method::PATCH, &connection.scoped(&path(secret)), &body)?,
                "run si org secret ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&described)?;
            } else {
                println!("{}", text(&described, "name"));
            }
        }
        Secret::Replace { secret } => {
            let value = read_value()?;
            let body = json!({ "value": value });
            let replaced: Value = auth::checked(
                connection.send_json(Method::PUT, &connection.scoped(&path(secret)), &body)?,
                "run si org secret ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&replaced)?;
            } else {
                println!("{}", text(&replaced, "name"));
            }
        }
        Secret::Rm { secret } => {
            let response =
                connection.send(Method::DELETE, &connection.scoped(&path(secret)), vec![])?;
            auth::checked(response, "run si org secret ls")?;
            if json_output {
                write_json(&delete_json(secret, reference_name("sec_", secret)))?;
            } else {
                eprintln!("deleted secret {secret}");
            }
        }
    }
    Ok(0)
}

fn path(secret: &str) -> String {
    format!("/secrets/{}", encode(secret))
}

/// The value of `si org secret create` and `si org secret replace`: standard input only, never a command-line argument.
fn read_value() -> Result<String> {
    if io::stdin().is_terminal() {
        return Err(usage(
            "pipe the secret value into standard input; it is never a command-line argument:\n  printf '%s' \"$KEY\" | si org secret create openai",
        ));
    }
    let value = crate::read_stdin()?
        .trim_end_matches(&['\r', '\n'][..])
        .to_string();
    if value.is_empty() {
        return Err(usage("the secret value from standard input is empty"));
    }
    Ok(value)
}

/// The expanded `--inject` and `--inject-rule` of a create: the explicit rules, and the environment that a preset adds (such as `GH_TOKEN`).
pub(crate) struct InjectionSettings {
    pub rules: Value,
    pub env: Vec<(String, String)>,
}

/// The explicit `secret_injections` of a create: `--inject PRESET:SECRET` expands the preset's rules, and
/// `--inject-rule DOMAIN:HEADER:SECRET[:PREFIX]` carries a custom rule. Both resolve a secret name or id to its id.
pub(crate) fn injection_rules(
    connection: &Connection,
    presets: &[String],
    rules: &[String],
) -> Result<InjectionSettings> {
    let catalog: Value = auth::checked(
        connection.send(Method::GET, "/secret-injection-presets", vec![])?,
        "run si login",
    )?
    .body_json()?;
    let secrets: Value = auth::checked(
        connection.send(Method::GET, &connection.scoped("/secrets"), vec![])?,
        "run si org secret ls",
    )?
    .body_json()?;
    let mut expanded = Vec::new();
    let mut env = Vec::new();
    for value in presets {
        let (preset_rules, preset_env) = preset_rule(&catalog, &secrets, value)?;
        expanded.extend(preset_rules);
        env.extend(preset_env);
    }
    expanded.extend(
        rules
            .iter()
            .map(|value| custom_rule(&secrets, value))
            .collect::<Result<Vec<_>>>()?,
    );
    Ok(InjectionSettings {
        rules: Value::Array(expanded),
        env,
    })
}

/// The rules and the environment of one `--inject PRESET:SECRET`, resolved to secret ids.
type PresetExpansion = (Vec<Value>, Vec<(String, String)>);

/// `PRESET:SECRET`: every rule of the preset, with the secret reference resolved to its id, and the preset's environment.
fn preset_rule(catalog: &Value, secrets: &Value, value: &str) -> Result<PresetExpansion> {
    let (id, reference) = value
        .split_once(':')
        .ok_or_else(|| usage("--inject takes PRESET:SECRET; run si svm create --help"))?;
    let rows = catalog
        .as_array()
        .ok_or("the API did not return the preset catalog")?;
    let preset = rows
        .iter()
        .find(|row| row["id"].as_str() == Some(id))
        .ok_or_else(|| {
            let known = rows
                .iter()
                .filter_map(|row| row["id"].as_str())
                .collect::<Vec<_>>()
                .join(", ");
            format!("no injection preset \"{id}\"; the presets are {known}")
        })?;
    let secret = secret_id(secrets, reference)?;
    let rules = preset["rules"]
        .as_array()
        .ok_or("a preset has no rules")?
        .iter()
        .map(|rule| {
            let mut rule = rule
                .as_object()
                .cloned()
                .ok_or("a preset rule is not an object")?;
            rule.insert("secret_id".into(), json!(secret));
            Ok(Value::Object(rule))
        })
        .collect::<Result<Vec<_>>>()?;
    let env = preset["env"]
        .as_object()
        .map(|env| {
            env.iter()
                .map(|(name, value)| {
                    value
                        .as_str()
                        .map(|value| (name.clone(), value.to_owned()))
                        .ok_or_else(|| "a preset environment value is not a string".into())
                })
                .collect::<Result<Vec<_>>>()
        })
        .transpose()?
        .unwrap_or_default();
    Ok((rules, env))
}

/// `DOMAIN:HEADER:SECRET[:PREFIX]`: only the first three colons split, so a prefix may hold more.
fn custom_rule(secrets: &Value, value: &str) -> Result<Value> {
    let mut parts = value.splitn(4, ':');
    let domain = parts.next().unwrap_or("");
    let header = parts.next().unwrap_or("");
    let reference = parts.next().unwrap_or("");
    let prefix = parts.next().unwrap_or("");
    if domain.is_empty() || header.is_empty() || reference.is_empty() {
        return Err(usage(
            "--inject-rule takes DOMAIN:HEADER:SECRET[:PREFIX]; run si svm create --help",
        ));
    }
    Ok(json!({
        "domain": domain,
        "header": header,
        "secret_id": secret_id(secrets, reference)?,
        "value_prefix": prefix,
    }))
}

/// The id of a secret from its id or name in the organization.
fn secret_id(secrets: &Value, reference: &str) -> Result<String> {
    let rows = secrets
        .as_array()
        .ok_or("the API did not return a secret list")?;
    rows.iter()
        .find(|row| {
            row["id"].as_str() == Some(reference) || row["name"].as_str() == Some(reference)
        })
        .and_then(|row| row["id"].as_str())
        .map(String::from)
        .ok_or_else(|| format!("no secret \"{reference}\"; run si org secret ls").into())
}
