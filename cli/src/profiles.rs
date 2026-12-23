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

/// Runs one `si profile` command and returns the process exit code.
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
                    eprintln!("no profiles; run si profile create <name>");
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
                                    row.get("inbox")
                                        .map_or_else(|| "any".into(), crate::inbox::senders_text),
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
                "run si profile ls",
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
                println!(
                    "senders:     {}",
                    body.get("inbox")
                        .map_or_else(|| "any".into(), crate::inbox::senders_text)
                );
                println!("filtering:   {}", filter_text(&body));
                println!("domains:     {}", domains_text(&body));
                println!("connections: {}", connections_text(&body));
                println!("labels:      {}", labels_text(&body));
                println!(
                    "updated:     {}",
                    timestamp(body.get("updated_ms").and_then(Value::as_i64).unwrap_or(0))
                );
            }
        }
        Profile::Create {
            name,
            from,
            default,
            env,
            email,
            allow_sender,
            egress_filter,
            allow_domain,
            connect,
            inject,
            inject_rule,
            label,
            toolsets,
        } => {
            let mut settings = env_object(env)?;
            let mut body = json!({
                "name": name,
                "inbox": inbox_object(*email || !allow_sender.is_empty(), (!allow_sender.is_empty()).then(|| json!(allow_sender))),
                "egress": egress_object(*egress_filter, (!allow_domain.is_empty()).then(|| json!(allow_domain))),
            });
            if !inject.is_empty() || !inject_rule.is_empty() {
                let injections = crate::secrets::injection_rules(&connection, inject, inject_rule)?;
                field(&mut body, "secret_injections", injections.rules);
                for (name, value) in injections.env {
                    settings.entry(name).or_insert_with(|| json!(value));
                }
            }
            field(&mut body, "env", json!(settings));
            if let Some(from) = from {
                field(&mut body, "from_svm", json!(from));
            }
            if *default {
                field(&mut body, "default", json!(true));
            }
            if let Some(names) = toolsets {
                field(
                    &mut body,
                    "toolsets",
                    json!(profile_toolsets(&connection, names)?),
                );
            }
            if !connect.is_empty() {
                field(&mut body, "connections", json!(connect));
            }
            if !label.is_empty() {
                field(
                    &mut body,
                    "labels",
                    labels_object(label, "si profile create --help")?,
                );
            }
            if let Some(project) = project {
                field(&mut body, "project", json!(project));
            }
            let profile: Value = auth::checked(
                connection.send_json(Method::POST, "/profiles", &body)?,
                "run si profile ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&profile)?;
            } else if let Some(from) = from {
                println!("created {} from {from}", text(&profile, "name"));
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
            connect,
            inject,
            inject_rule,
            label,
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
                && connect.is_empty()
                && inject.is_empty()
                && inject_rule.is_empty()
                && label.is_empty()
                && toolsets.is_none()
            {
                return Err(usage(
                    "give a field to change; run si profile update --help",
                ));
            }
            let current: Value = auth::checked(
                connection.send(Method::GET, &connection.scoped(&path(profile)), vec![])?,
                "run si profile ls",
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
            let mut settings = if env.is_empty() {
                current
                    .get("env")
                    .and_then(Value::as_object)
                    .cloned()
                    .unwrap_or_default()
            } else {
                env_object(env)?
            };
            let mut body = json!({
                "name": name.clone().unwrap_or_else(|| text(&current, "name")),
                "inbox": inbox_object(enabled, Some(current_senders)),
                "egress": egress_object(filtering, Some(current_domains)),
            });
            if !inject.is_empty() || !inject_rule.is_empty() {
                let injections = crate::secrets::injection_rules(&connection, inject, inject_rule)?;
                field(&mut body, "secret_injections", injections.rules);
                for (name, value) in injections.env {
                    if !settings.contains_key(&name) {
                        settings.insert(name, json!(value));
                    }
                }
            }
            field(&mut body, "env", json!(settings));
            if !connect.is_empty() {
                field(&mut body, "connections", json!(connect));
            }
            if !label.is_empty() {
                field(
                    &mut body,
                    "labels",
                    labels_object(label, "si profile update --help")?,
                );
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
                "run si profile ls",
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
            auth::checked(response, "run si profile ls")?;
            if json_output {
                write_json(&delete_json(profile, reference_name("prof_", profile)))?;
            } else {
                eprintln!("deleted profile {profile}");
            }
        }
        Profile::Apply { profile, svm } => {
            let reference = connection.reference(Some(svm))?;
            let path = connection.svm_endpoint(&reference, "/apply-profile");
            let answer: Value = auth::checked(
                connection.send_json(Method::POST, &path, &json!({"profile": profile}))?,
                "run si profile ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&answer)?;
            } else {
                print_applied(&connection, profile, svm, &answer);
            }
        }
        Profile::Default { name, none } => {
            let (project_ref, profile_name, profile_id) = match name {
                Some(name) => {
                    let row: Value = auth::checked(
                        connection.send(Method::GET, &connection.scoped(&path(name)), vec![])?,
                        "run si profile ls",
                    )?
                    .body_json()?;
                    let id = row
                        .get("id")
                        .and_then(Value::as_str)
                        .filter(|id| !id.is_empty())
                        .unwrap_or(name.as_str())
                        .to_owned();
                    let display = row
                        .get("name")
                        .and_then(Value::as_str)
                        .filter(|name| !name.is_empty())
                        .unwrap_or(name.as_str())
                        .to_owned();
                    let project_ref = row
                        .get("project")
                        .and_then(Value::as_str)
                        .filter(|project| !project.is_empty())
                        .map(str::to_owned)
                        .or_else(|| project.map(str::to_owned))
                        .unwrap_or_else(|| "default".to_owned());
                    (project_ref, Some(display), id)
                }
                None => (project.unwrap_or("default").to_owned(), None, String::new()),
            };
            let default_profile = if *none {
                Value::Null
            } else {
                json!(profile_id)
            };
            let updated: Value = auth::checked(
                connection.send_json(
                    Method::PATCH,
                    &format!("/projects/{}", encode(&project_ref)),
                    &json!({"default_profile": default_profile}),
                )?,
                "run si profile default --help",
            )?
            .body_json()?;
            if json_output {
                write_json(&updated)?;
            } else if let Some(name) = profile_name {
                println!("{name}");
            }
        }
    }
    Ok(0)
}

fn path(profile: &str) -> String {
    format!("/profiles/{}", encode(profile))
}

/// The default profile of the project and its display name, or None when the project has none.
pub(crate) fn default_profile(
    connection: &Connection,
    project: Option<&str>,
) -> Result<Option<(String, String)>> {
    let reference = project.unwrap_or("default");
    let response = connection.send(
        Method::GET,
        &format!("/projects/{}", encode(reference)),
        vec![],
    )?;
    // A key that creates SVMs may have no right to read the project: it creates without a default.
    if matches!(
        response.status(),
        reqwest::StatusCode::FORBIDDEN | reqwest::StatusCode::NOT_FOUND
    ) {
        return Ok(None);
    }
    let row: Value = auth::checked(response, "run si profile ls")?.body_json()?;
    let Some(id) = row
        .get("default_profile")
        .and_then(Value::as_str)
        .filter(|id| !id.is_empty())
    else {
        return Ok(None);
    };
    let name = profile_name_or_id(connection, id);
    Ok(Some((id.to_owned(), name)))
}

fn profile_name_or_id(connection: &Connection, id: &str) -> String {
    let path = connection.scoped(&path(id));
    if let Ok(response) = connection.send(Method::GET, &path, vec![])
        && response.status().is_success()
        && let Ok(row) = response.body_json::<Value>()
        && let Some(name) = row
            .get("name")
            .and_then(Value::as_str)
            .filter(|name| !name.is_empty())
    {
        return name.to_owned();
    }
    id.to_owned()
}

fn print_applied(connection: &Connection, profile: &str, svm: &str, answer: &Value) {
    let added = string_list(answer, "added");
    let changed = string_list(answer, "changed");
    let generic = ["connections", "env", "toolsets"];
    let needs_profile = added
        .iter()
        .chain(changed.iter())
        .any(|item| generic.contains(&item.as_str()));
    let details = needs_profile
        .then(|| profile_detail(connection, profile))
        .flatten();
    let added = expand_applied(added, details.as_ref());
    let changed = expand_applied(changed, details.as_ref());
    let mut parts = Vec::new();
    if !added.is_empty() {
        parts.push(format!("added {}", added.join(", ")));
    }
    if !changed.is_empty() {
        parts.push(format!("changed {}", changed.join(", ")));
    }
    if parts.is_empty() {
        println!("{svm}: no changes");
    } else {
        println!("{svm}: {}", parts.join("; "));
    }
}

fn profile_detail(connection: &Connection, profile: &str) -> Option<Value> {
    let response = connection
        .send(Method::GET, &connection.scoped(&path(profile)), vec![])
        .ok()?;
    if !response.status().is_success() {
        return None;
    }
    response.body_json().ok()
}

fn string_list(answer: &Value, key: &str) -> Vec<String> {
    answer
        .get(key)
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |items| {
            items
                .iter()
                .filter_map(Value::as_str)
                .map(str::to_owned)
                .collect()
        })
}

fn expand_applied(items: Vec<String>, profile: Option<&Value>) -> Vec<String> {
    let mut expanded = Vec::new();
    for item in items {
        match item.as_str() {
            "connections" => {
                let names = profile.map_or_else(Vec::new, profile_connections);
                if names.is_empty() {
                    expanded.push(item);
                } else {
                    expanded.extend(names);
                }
            }
            "env" => {
                let keys = profile.map_or_else(Vec::new, |body| {
                    body.get("env")
                        .and_then(Value::as_object)
                        .map_or_else(Vec::new, |env| env.keys().cloned().collect())
                });
                if keys.is_empty() {
                    expanded.push(item);
                } else {
                    expanded.extend(keys);
                }
            }
            "toolsets" => {
                let count = profile
                    .and_then(|body| body.get("toolsets"))
                    .and_then(Value::as_array)
                    .map(Vec::len);
                if let Some(count) = count {
                    expanded.push(format!("{count} toolsets"));
                } else {
                    expanded.push(item);
                }
            }
            _ => expanded.push(item),
        }
    }
    expanded
}

fn profile_connections(body: &Value) -> Vec<String> {
    body.get("connections")
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |items| {
            items
                .iter()
                .filter_map(|item| {
                    item.as_str().map(str::to_owned).or_else(|| {
                        item.get("connection")
                            .and_then(Value::as_str)
                            .map(str::to_owned)
                    })
                })
                .filter(|name| !name.is_empty())
                .collect()
        })
}

fn connections_text(body: &Value) -> String {
    let names = profile_connections(body);
    if names.is_empty() {
        "none".into()
    } else {
        names.join(", ")
    }
}

fn labels_text(body: &Value) -> String {
    let labels = body
        .get("labels")
        .and_then(Value::as_object)
        .map_or_else(Vec::new, |labels| {
            labels
                .iter()
                .map(|(key, value)| {
                    format!(
                        "{key}={}",
                        value
                            .as_str()
                            .map_or_else(|| value.to_string(), str::to_owned)
                    )
                })
                .collect()
        });
    if labels.is_empty() {
        "none".into()
    } else {
        labels.join(", ")
    }
}

fn labels_object(values: &[String], hint: &str) -> Result<Value> {
    let mut labels = Map::new();
    for value in values {
        let (key, value) = crate::client::label_pair(value, hint)?;
        labels.insert(key.to_owned(), json!(value));
    }
    Ok(Value::Object(labels))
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
            .ok_or_else(|| usage("--env takes KEY=VALUE; run si profile --help"))?;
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
