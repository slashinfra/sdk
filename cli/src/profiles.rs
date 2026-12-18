use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Profile, delete_json, reference_name},
    json::{field, table, text, timestamp, write_json},
    svm::toolset_names,
    usage,
};
use reqwest::Method;
use serde_json::{Map, Value, json};

/// Runs one `si org profile` command and returns the process exit code.
pub(super) fn run(command: &Profile, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Profile::Ls => {
            let rows: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped("/profiles"), vec![])?,
                "run si login",
            )?
            .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a profile list")?;
                if rows.is_empty() {
                    eprintln!("no profiles; run si org profile create <name>");
                } else {
                    table(
                        &[
                            "id", "name", "toolsets", "env", "inbox", "senders", "filter",
                            "domains", "updated",
                        ],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "id"),
                                    text(row, "name"),
                                    toolsets_text(row),
                                    count_of(row, "env").to_string(),
                                    inbox_text(row),
                                    senders_text(row),
                                    filter_text(row),
                                    domains_text(row),
                                    timestamp(row["updated_ms"].as_i64().unwrap_or(0)),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Profile::Show { profile } => {
            let body: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped(&path(profile)), vec![])?,
                "run si org profile ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("id:          {}", text(&body, "id"));
                println!("name:        {}", text(&body, "name"));
                println!("toolsets:    {}", toolsets_text(&body));
                println!("env:         {}", env_text(&body));
                println!("inbox:       {}", inbox_text(&body));
                println!("senders:     {}", senders_text(&body));
                println!("filtering:   {}", filter_text(&body));
                println!("domains:     {}", domains_text(&body));
                println!(
                    "github:      {}",
                    body.get("github").and_then(Value::as_str).unwrap_or("off")
                );
                println!(
                    "updated:     {}",
                    timestamp(body.get("updated_ms").and_then(Value::as_i64).unwrap_or(0))
                );
            }
        }
        Profile::Create {
            name,
            env,
            email,
            allow_sender,
            egress_filter,
            allow_domain,
            github,
            toolsets,
        } => {
            let mut body = json!({
                "name": name,
                "env": env_object(env)?,
                "inbox": inbox_object(*email || !allow_sender.is_empty(), (!allow_sender.is_empty()).then(|| json!(allow_sender))),
                "egress": egress_object(*egress_filter, (!allow_domain.is_empty()).then(|| json!(allow_domain))),
            });
            if let Some(names) = toolsets {
                field(
                    &mut body,
                    "toolsets",
                    json!(profile_toolsets(&connection, names)?),
                );
            }
            if let Some(project) = project {
                field(&mut body, "project", json!(project));
            }
            if let Some(github) = github {
                field(
                    &mut body,
                    "github",
                    json!(crate::connections::github_connection(&connection, github)?),
                );
            }
            let profile: Value = auth::checked(
                connection.send_json(Method::POST, "/profiles", &body)?,
                "run si org profile ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&profile)?;
            } else {
                println!("{}", text(&profile, "name"));
            }
        }
        Profile::Update {
            profile,
            name,
            env,
            email,
            no_email,
            allow_sender,
            egress_filter,
            no_egress_filter,
            allow_domain,
            github,
            no_github,
            toolsets,
        } => {
            if name.is_none()
                && env.is_empty()
                && !*email
                && !*no_email
                && allow_sender.is_empty()
                && !*egress_filter
                && !*no_egress_filter
                && allow_domain.is_empty()
                && github.is_none()
                && !*no_github
                && toolsets.is_none()
            {
                return Err(usage(
                    "give a field to change; run si org profile update --help",
                ));
            }
            let current: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped(&path(profile)), vec![])?,
                "run si org profile ls",
            )?
            .body_json()?;
            let current_inbox = current.get("inbox");
            let current_senders = if allow_sender.is_empty() {
                current_inbox
                    .and_then(|inbox| inbox.get("allowed_senders"))
                    .cloned()
                    .unwrap_or(Value::Null)
            } else {
                json!(allow_sender)
            };
            let enabled = if *email {
                true
            } else if *no_email {
                false
            } else {
                current_inbox
                    .and_then(|inbox| inbox.get("enabled"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false)
            };
            let current_egress = current.get("egress");
            let current_domains = if allow_domain.is_empty() {
                current_egress
                    .and_then(|egress| egress.get("allowed_domains"))
                    .cloned()
                    .unwrap_or(Value::Null)
            } else {
                json!(allow_domain)
            };
            let filtering = if *egress_filter {
                true
            } else if *no_egress_filter {
                false
            } else {
                current_egress
                    .and_then(|egress| egress.get("filtering"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false)
            };
            let mut body = json!({
                "name": name.clone().unwrap_or_else(|| text(&current, "name")),
                "env": if env.is_empty() { current.get("env").cloned().unwrap_or(Value::Null) } else { json!(env_object(env)?) },
                "inbox": inbox_object(enabled, Some(current_senders)),
                "egress": egress_object(filtering, Some(current_domains)),
            });
            let github = match (github, no_github) {
                (Some(github), _) => Some(json!(crate::connections::github_connection(
                    &connection,
                    github
                )?)),
                (None, true) => Some(Value::Null),
                (None, false) => None,
            };
            if let Some(github) = github {
                field(&mut body, "github", github);
            }
            if let Some(names) = toolsets {
                field(
                    &mut body,
                    "toolsets",
                    json!(profile_toolsets(&connection, names)?),
                );
            }
            let updated: Value = auth::checked(
                connection.send_json(Method::PUT, &connection.scoped(&path(profile)), &body)?,
                "run si org profile ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&updated)?;
            } else {
                println!("{}", text(&updated, "name"));
            }
        }
        Profile::Rm { profile } => {
            let response =
                connection.send(Method::DELETE, &connection.scoped(&path(profile)), vec![])?;
            auth::checked(response, "run si org profile ls")?;
            if json_output {
                write_json(&delete_json(profile, reference_name("prof_", profile)))?;
            } else {
                eprintln!("deleted profile {profile}");
            }
        }
    }
    Ok(0)
}

fn path(profile: &str) -> String {
    format!("/profiles/{}", encode(profile))
}

/// The stored toolsets of `--toolsets`: `none` is an empty list, `all` every visible toolset of the catalog, else the names.
fn profile_toolsets(connection: &Connection, value: &str) -> Result<Vec<String>> {
    match value {
        "none" => Ok(Vec::new()),
        "all" => {
            let catalog: Value = auth::checked(
                connection.send(Method::GET, "/toolsets", vec![])?,
                "run si svm toolsets",
            )?
            .body_json()?;
            let items = catalog
                .get("items")
                .and_then(Value::as_array)
                .ok_or("the API did not return a toolset catalog")?;
            Ok(items
                .iter()
                .filter(|item| item.get("implicit").and_then(Value::as_bool) != Some(true))
                .filter_map(|item| item.get("name").and_then(Value::as_str))
                .map(String::from)
                .collect())
        }
        names => Ok(toolset_names(names)),
    }
}

/// A repeated `--env KEY=VALUE` list as one object; the first `=` splits the pair, so a value may hold more.
pub(crate) fn env_object(values: &[String]) -> Result<Map<String, Value>> {
    let mut env = Map::new();
    for pair in values {
        let (name, value) = pair
            .split_once('=')
            .ok_or_else(|| usage("--env takes KEY=VALUE; run si org profile --help"))?;
        if name.is_empty() {
            return Err(usage("--env takes a non-empty NAME in KEY=VALUE"));
        }
        env.insert(name.into(), json!(value));
    }
    Ok(env)
}

/// The inbox block of a create or an update; the sender rule is omitted when it is not given.
fn inbox_object(enabled: bool, senders: Option<Value>) -> Value {
    let mut inbox = json!({ "enabled": enabled });
    if let Some(senders) = senders {
        field(&mut inbox, "allowed_senders", senders);
    }
    inbox
}

/// The egress block of a create or an update; the domain list is omitted when it is not given.
fn egress_object(filtering: bool, domains: Option<Value>) -> Value {
    let mut egress = json!({ "filtering": filtering });
    if let Some(domains) = domains {
        field(&mut egress, "allowed_domains", domains);
    }
    egress
}

fn count_of(row: &Value, field: &str) -> usize {
    row.get(field)
        .and_then(Value::as_object)
        .map_or(0, Map::len)
}

fn env_text(body: &Value) -> String {
    let pairs: Vec<String> =
        body.get("env")
            .and_then(Value::as_object)
            .map_or_else(Vec::new, |env| {
                env.iter()
                    .map(|(name, value)| format!("{name}={}", value.as_str().unwrap_or("")))
                    .collect()
            });
    if pairs.is_empty() {
        "-".into()
    } else {
        pairs.join(", ")
    }
}

fn senders_text(body: &Value) -> String {
    match body
        .get("inbox")
        .and_then(|inbox| inbox.get("allowed_senders"))
    {
        Some(Value::Array(senders)) if senders.is_empty() => "none".into(),
        Some(Value::Array(senders)) => senders
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", "),
        _ => "any".into(),
    }
}

fn inbox_text(body: &Value) -> String {
    if body
        .get("inbox")
        .and_then(|inbox| inbox.get("enabled"))
        .and_then(Value::as_bool)
        == Some(true)
    {
        "on".into()
    } else {
        "off".into()
    }
}

fn filter_text(body: &Value) -> String {
    if body
        .get("egress")
        .and_then(|egress| egress.get("filtering"))
        .and_then(Value::as_bool)
        == Some(true)
    {
        "on".into()
    } else {
        "off".into()
    }
}

fn domains_text(body: &Value) -> String {
    let domains: Vec<&str> = body
        .get("egress")
        .and_then(|egress| egress.get("allowed_domains"))
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |domains| {
            domains.iter().filter_map(Value::as_str).collect()
        });
    if domains.is_empty() {
        "-".into()
    } else {
        domains.join(",")
    }
}

fn toolsets_text(body: &Value) -> String {
    match body.get("toolsets") {
        Some(Value::Array(names)) if names.is_empty() => "no toolsets".into(),
        Some(Value::Array(names)) => names
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", "),
        _ => "not set".into(),
    }
}
