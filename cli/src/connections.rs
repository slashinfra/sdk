use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{ConnectionCommand, delete_json, reference_name},
    config::{clear_pending_tailscale, pending_tailscale, set_pending_tailscale},
    json::{field, table, text, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::{
    io::{self, IsTerminal, Write},
    time::{Duration, Instant},
};

/// Runs one `si connection` command and returns the process exit code.
pub(super) fn run(
    command: &ConnectionCommand,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        ConnectionCommand::Add {
            provider,
            url,
            name,
            scope,
            tag,
            client_id,
            client_secret_stdin,
            token_stdin,
            host,
            username,
            role_arn,
            key_file,
            header,
            issuer,
            authorize_url,
            token_url,
            no_wait,
        } => {
            let Some(provider) = provider.as_deref() else {
                return list_providers(&connection, json_output);
            };
            if provider == "registry" {
                reject(
                    provider,
                    &[
                        ("--url", url.is_some()),
                        ("--scope", !scope.is_empty()),
                        ("--tag", tag.is_some()),
                        ("--client-id", client_id.is_some()),
                        ("--client-secret-stdin", *client_secret_stdin),
                        ("--header", header.is_some()),
                        ("--issuer", issuer.is_some()),
                        ("--authorize-url", authorize_url.is_some()),
                        ("--token-url", token_url.is_some()),
                        ("--no-wait", *no_wait),
                    ],
                )?;
                if host.len() != 1 {
                    return Err(usage(
                        "add one --host with registry; run si connection add registry --help",
                    ));
                }
                let mut body = registry_body(
                    host.first().map(String::as_str),
                    username.as_deref(),
                    *token_stdin,
                    role_arn.as_deref(),
                    key_file.as_deref(),
                )?;
                if let Some(name) = name {
                    field(&mut body, "name", json!(name));
                }
                project_field(&mut body, project);
                let answer: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si connection add registry --help",
                )?
                .body_json()?;
                created_answer(
                    &connection,
                    &answer,
                    json_output,
                    provider,
                    *no_wait,
                    true,
                    None,
                )
            } else if provider == "tailscale" {
                reject(
                    provider,
                    &[
                        ("--url", url.is_some()),
                        ("--scope", !scope.is_empty()),
                        ("--client-secret-stdin", *client_secret_stdin),
                        ("--token-stdin", *token_stdin),
                        ("--host", !host.is_empty()),
                        ("--username", username.is_some()),
                        ("--role-arn", role_arn.is_some()),
                        ("--key-file", key_file.is_some()),
                        ("--header", header.is_some()),
                        ("--issuer", issuer.is_some()),
                        ("--authorize-url", authorize_url.is_some()),
                        ("--token-url", token_url.is_some()),
                        ("--no-wait", *no_wait),
                    ],
                )?;
                let key = pending_key(&connection, project);
                if let Some(client_id) = client_id.as_deref()
                    && let Some(pending) = pending_tailscale(&key)?
                {
                    let tag = tag
                        .as_deref()
                        .filter(|value| !value.is_empty())
                        .unwrap_or(&pending.tag);
                    return finish_tailscale(
                        &connection,
                        &key,
                        &pending.id,
                        tag,
                        client_id,
                        json_output,
                        false,
                    );
                }
                let mut body = json!({"provider": "tailscale"});
                if let Some(name) = name {
                    field(&mut body, "name", json!(name));
                }
                if let Some(tag) = tag {
                    field(&mut body, "tag", json!(tag));
                }
                project_field(&mut body, project);
                let answer: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si connection add tailscale --help",
                )?
                .body_json()?;
                if answer.get("setup").is_some() {
                    tailscale_flow(
                        &connection,
                        &answer,
                        json_output,
                        client_id.as_deref(),
                        project,
                        tag.as_deref().unwrap_or(""),
                        false,
                    )
                } else {
                    created_answer(
                        &connection,
                        &answer,
                        json_output,
                        provider,
                        false,
                        false,
                        None,
                    )
                }
            } else if provider == "token" {
                reject(
                    provider,
                    &[
                        ("--url", url.is_some()),
                        ("--scope", !scope.is_empty()),
                        ("--tag", tag.is_some()),
                        ("--client-id", client_id.is_some()),
                        ("--client-secret-stdin", *client_secret_stdin),
                        ("--username", username.is_some()),
                        ("--role-arn", role_arn.is_some()),
                        ("--key-file", key_file.is_some()),
                        ("--issuer", issuer.is_some()),
                        ("--authorize-url", authorize_url.is_some()),
                        ("--token-url", token_url.is_some()),
                        ("--no-wait", *no_wait),
                    ],
                )?;
                let name = name.as_deref().ok_or_else(|| {
                    usage(
                        "name the token connection with --name; run si connection add token --help",
                    )
                })?;
                if host.is_empty() {
                    return Err(usage(
                        "give --host with the token connection; run si connection add token --help",
                    ));
                }
                if !*token_stdin {
                    return Err(usage(
                        "read the token from standard input with --token-stdin; run si connection add token --help",
                    ));
                }
                let token = read_token(provider)?;
                let mut body = json!({
                    "provider": "token",
                    "name": name,
                    "hosts": host,
                    "token": token,
                });
                if let Some(header) = header {
                    let (header, prefix) = token_header(header)?;
                    field(&mut body, "header", json!(header));
                    if let Some(prefix) = prefix {
                        field(&mut body, "prefix", json!(prefix));
                    }
                }
                project_field(&mut body, project);
                let answer: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si connection add token --help",
                )?
                .body_json()?;
                created_answer(
                    &connection,
                    &answer,
                    json_output,
                    provider,
                    false,
                    false,
                    None,
                )
            } else if provider == "mcp" {
                reject(
                    provider,
                    &[
                        ("--scope", !scope.is_empty()),
                        ("--tag", tag.is_some()),
                        ("--client-secret-stdin", *client_secret_stdin),
                        ("--host", !host.is_empty()),
                        ("--username", username.is_some()),
                        ("--role-arn", role_arn.is_some()),
                        ("--key-file", key_file.is_some()),
                        ("--header", header.is_some()),
                        ("--issuer", issuer.is_some()),
                        ("--authorize-url", authorize_url.is_some()),
                        ("--token-url", token_url.is_some()),
                    ],
                )?;
                let url = url.as_deref().ok_or_else(|| {
                    usage("give the HTTPS URL of the MCP server; run si connection add mcp --help")
                })?;
                let mut body = json!({"provider": "mcp", "url": url});
                if let Some(name) = name {
                    field(&mut body, "name", json!(name));
                }
                if let Some(client_id) = client_id {
                    field(&mut body, "client_id", json!(client_id));
                }
                if *token_stdin {
                    let token = read_token(provider)?;
                    field(&mut body, "token", json!(token));
                }
                project_field(&mut body, project);
                let answer: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si connection add mcp --help",
                )?
                .body_json()?;
                created_answer(
                    &connection,
                    &answer,
                    json_output,
                    provider,
                    *no_wait,
                    false,
                    None,
                )
            } else if provider == "oauth-app" {
                reject(
                    provider,
                    &[
                        ("--url", url.is_some()),
                        ("--tag", tag.is_some()),
                        ("--token-stdin", *token_stdin),
                        ("--username", username.is_some()),
                        ("--role-arn", role_arn.is_some()),
                        ("--key-file", key_file.is_some()),
                        ("--header", header.is_some()),
                    ],
                )?;
                let name = name.as_deref().ok_or_else(|| {
                    usage("name the OAuth app with --name; run si connection add oauth-app --help")
                })?;
                let client_id = client_id.as_deref().ok_or_else(|| {
                    usage(
                        "give --client-id with an OAuth app; run si connection add oauth-app --help",
                    )
                })?;
                if !*client_secret_stdin {
                    return Err(usage(
                        "read the client secret from standard input with --client-secret-stdin; run si connection add oauth-app --help",
                    ));
                }
                if scope.is_empty() {
                    return Err(usage(
                        "give at least one --scope with an OAuth app; run si connection add oauth-app --help",
                    ));
                }
                if host.is_empty() {
                    return Err(usage(
                        "give at least one --host with an OAuth app; run si connection add oauth-app --help",
                    ));
                }
                let endpoints = oauth_app_endpoints(
                    issuer.as_deref(),
                    authorize_url.as_deref(),
                    token_url.as_deref(),
                )?;
                let client_secret = crate::read_stdin_secret(
                    "pipe the OAuth client secret into standard input; it is never a command-line argument:\n  printf '%s' \"$SECRET\" | si connection add oauth-app --name ID --client-id ID --client-secret-stdin ...",
                    "the client secret from standard input is empty",
                )?;
                let mut body = json!({
                    "provider": "oauth_app",
                    "name": name,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "scopes": scope,
                    "hosts": host,
                });
                match endpoints {
                    OAuthAppEndpoints::Issuer(issuer) => {
                        field(&mut body, "issuer", json!(issuer));
                    }
                    OAuthAppEndpoints::Urls {
                        authorize_url,
                        token_url,
                    } => {
                        field(&mut body, "authorize_url", json!(authorize_url));
                        field(&mut body, "token_url", json!(token_url));
                    }
                }
                project_field(&mut body, project);
                let answer: Value = auth::checked(
                    connection.send_json(Method::POST, "/connections", &body)?,
                    "run si connection add oauth-app --help",
                )?
                .body_json()?;
                created_answer(
                    &connection,
                    &answer,
                    json_output,
                    provider,
                    *no_wait,
                    false,
                    None,
                )
            } else {
                let catalog = providers(&connection)?;
                let row = resolve_service(&catalog, provider)?;
                let id = row
                    .get("id")
                    .and_then(Value::as_str)
                    .ok_or("the API did not name the service")?;
                let label = row
                    .get("label")
                    .and_then(Value::as_str)
                    .filter(|label| !label.is_empty())
                    .unwrap_or(id);
                if let Some(ways) = row.get("ways").and_then(Value::as_array) {
                    let has_token = ways.iter().any(|way| way.as_str() == Some("token"));
                    let only_token =
                        has_token && ways.iter().all(|way| way.as_str() == Some("token"));
                    if only_token && !*token_stdin {
                        return Err(usage(format!(
                            "{label} takes an API key; pipe it in:\n  printf '%s' \"$TOKEN\" | si connection add {id} --token-stdin"
                        )));
                    }
                    if *token_stdin && !has_token {
                        return Err(usage(format!(
                            "{label} connects with a sign-in, not a token; run si connection add {id}"
                        )));
                    }
                }
                if *token_stdin {
                    reject(
                        id,
                        &[
                            ("--url", url.is_some()),
                            ("--scope", !scope.is_empty()),
                            ("--tag", tag.is_some()),
                            ("--client-id", client_id.is_some()),
                            ("--client-secret-stdin", *client_secret_stdin),
                            ("--host", !host.is_empty()),
                            ("--username", username.is_some()),
                            ("--role-arn", role_arn.is_some()),
                            ("--key-file", key_file.is_some()),
                            ("--header", header.is_some()),
                            ("--issuer", issuer.is_some()),
                            ("--authorize-url", authorize_url.is_some()),
                            ("--token-url", token_url.is_some()),
                            ("--no-wait", *no_wait),
                        ],
                    )?;
                    let token = read_token(id)?;
                    let mut body = json!({
                        "provider": "token",
                        "service": id,
                        "name": name.as_deref().unwrap_or(id),
                        "token": token,
                    });
                    project_field(&mut body, project);
                    let answer: Value = auth::checked(
                        connection.send_json(Method::POST, "/connections", &body)?,
                        "run si connection add --help",
                    )?
                    .body_json()?;
                    created_answer(&connection, &answer, json_output, id, *no_wait, false, None)
                } else {
                    reject(
                        id,
                        &[
                            ("--url", url.is_some()),
                            ("--tag", tag.is_some()),
                            ("--client-id", client_id.is_some()),
                            ("--client-secret-stdin", *client_secret_stdin),
                            ("--host", !host.is_empty()),
                            ("--username", username.is_some()),
                            ("--role-arn", role_arn.is_some()),
                            ("--key-file", key_file.is_some()),
                            ("--header", header.is_some()),
                            ("--issuer", issuer.is_some()),
                            ("--authorize-url", authorize_url.is_some()),
                            ("--token-url", token_url.is_some()),
                        ],
                    )?;
                    let mut body = json!({"provider": id});
                    if let Some(name) = name {
                        field(&mut body, "name", json!(name));
                    }
                    if !scope.is_empty() {
                        field(&mut body, "scopes", json!(scope));
                    }
                    project_field(&mut body, project);
                    let answer: Value = auth::checked(
                        connection.send_json(Method::POST, "/connections", &body)?,
                        "run si connection add --help",
                    )?
                    .body_json()?;
                    created_answer(&connection, &answer, json_output, id, *no_wait, false, None)
                }
            }
        }
        ConnectionCommand::Ls => list(&connection, json_output),
        ConnectionCommand::Show {
            connection: reference,
        } => {
            let row: Value = auth::checked(
                connection.send(
                    Method::GET,
                    &connection.scoped(&format!("/connections/{}", encode(reference))),
                    vec![],
                )?,
                "run si connection ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                let used = row.get("used_by").and_then(Value::as_object);
                let count = used
                    .and_then(|used| used.get("count"))
                    .and_then(Value::as_u64)
                    .unwrap_or(0);
                println!("id:          {}", text(&row, "id"));
                println!("name:        {}", name_of(&row, reference));
                println!("project:     {}", text(&row, "project"));
                println!("provider:    {}", text(&row, "provider"));
                if let Some(service) = row.get("service").and_then(Value::as_str) {
                    println!("service:     {service}");
                }
                println!("account:     {}", text(&row, "account"));
                if let Some(url) = row.get("url").and_then(Value::as_str) {
                    println!("url:         {url}");
                }
                println!("status:      {}", text(&row, "status"));
                println!("used by:     {count}");
                if text(&row, "provider") == "github" {
                    print_repositories(&connection, reference)?;
                }
            }
            Ok(0)
        }
        ConnectionCommand::Rename {
            connection: reference,
            name,
        } => {
            let row: Value = auth::checked(
                connection.send_json(
                    Method::PATCH,
                    &connection.scoped(&format!("/connections/{}", encode(reference))),
                    &json!({"name": name}),
                )?,
                "run si connection ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                println!("renamed to {}", text(&row, "name"));
            }
            Ok(0)
        }
        ConnectionCommand::Reconnect {
            connection: reference,
        } => {
            let answer: Value = auth::checked(
                connection.send(
                    Method::POST,
                    &connection.scoped(&format!("/connections/{}/reconnect", encode(reference))),
                    vec![],
                )?,
                &format!("run si connection reconnect {reference}"),
            )?
            .body_json()?;
            if answer.get("setup").is_some() {
                tailscale_flow(&connection, &answer, json_output, None, project, "", true)
            } else {
                created_answer(
                    &connection,
                    &answer,
                    json_output,
                    reference,
                    false,
                    false,
                    Some(reference),
                )
            }
        }
        ConnectionCommand::Rm {
            connection: reference,
        } => {
            let response = connection.send(
                Method::DELETE,
                &connection.scoped(&format!("/connections/{}", encode(reference))),
                vec![],
            )?;
            auth::checked(response, "run si connection ls")?;
            if json_output {
                write_json(&delete_json(reference, reference_name("conn_", reference)))?;
            } else {
                eprintln!("deleted connection {reference}");
            }
            Ok(0)
        }
        ConnectionCommand::Attach { svm, connections } => {
            let reference = connection.reference(Some(svm))?;
            let mut answer = Value::Null;
            for name in connections {
                if name.is_empty() {
                    return Err(usage(
                        "name a connection to attach; run si connection attach --help",
                    ));
                }
                let path =
                    connection.svm_endpoint(&reference, &format!("/connections/{}", encode(name)));
                let response = connection.send(Method::PUT, &path, vec![])?;
                match auth::checked(response, "run si connection ls") {
                    Ok(response) => {
                        answer = response.body_json()?;
                    }
                    Err(error) => {
                        if error
                            .downcast_ref::<auth::ApiError>()
                            .and_then(auth::ApiError::code)
                            == Some("connection_not_active")
                        {
                            let message = format!(
                                "{name} needs reconnecting: si connection reconnect {name}"
                            );
                            return Err(Box::new(crate::Failure {
                                message,
                                code: 1,
                                error_code: Some("connection_not_active".to_owned()),
                                fix: format!("run si connection reconnect {name}"),
                                next: Some(format!("si connection reconnect {name}")),
                            }));
                        }
                        return Err(error);
                    }
                }
            }
            if json_output {
                write_json(&answer)?;
            }
            Ok(0)
        }
        ConnectionCommand::Detach {
            svm,
            connection: name,
        } => {
            let reference = connection.reference(Some(svm))?;
            let path =
                connection.svm_endpoint(&reference, &format!("/connections/{}", encode(name)));
            let answer: Value = auth::checked(
                connection.send(Method::DELETE, &path, vec![])?,
                "run si connection ls",
            )?
            .body_json()?;
            if json_output {
                write_json(&answer)?;
            }
            Ok(0)
        }
    }
}

fn list(connection: &Connection, json_output: bool) -> Result<u8> {
    let rows: Value = auth::checked(
        connection.send(Method::GET, &connection.scoped("/connections"), vec![])?,
        "run si login",
    )?
    .body_json()?;
    if json_output {
        write_json(&rows)?;
        return Ok(0);
    }
    let rows = rows
        .as_array()
        .ok_or("the API did not return a connection list")?;
    if rows.is_empty() {
        eprintln!("no connections; run si connection add github");
        return Ok(0);
    }
    table(
        &["NAME", "PROVIDER", "ACCOUNT", "STATUS"],
        rows.iter()
            .map(|row| {
                vec![
                    name_of(row, "connection"),
                    row.get("service")
                        .and_then(Value::as_str)
                        .filter(|service| !service.is_empty())
                        .map_or_else(|| text(row, "provider"), str::to_owned),
                    text(row, "account"),
                    text(row, "status"),
                ]
            })
            .collect(),
    )?;
    Ok(0)
}

fn providers(connection: &Connection) -> Result<Value> {
    auth::checked(
        connection.send(Method::GET, "/connection-providers", vec![])?,
        "run si connection add --help",
    )?
    .body_json()
}

fn provider_id(row: &Value) -> String {
    let id = row.get("id").and_then(Value::as_str).unwrap_or("");
    if id == "oauth_app" {
        "oauth-app".into()
    } else {
        id.into()
    }
}

fn provider_description(row: &Value) -> String {
    match row.get("id").and_then(Value::as_str) {
        Some("mcp") => "Any MCP server by its URL.".into(),
        Some("token") => "An API key or token for hosts that you name.".into(),
        Some("oauth_app" | "oauth-app") => "Your own OAuth app.".into(),
        Some("registry") => "A private container registry.".into(),
        _ => row
            .get("description")
            .and_then(Value::as_str)
            .unwrap_or("")
            .into(),
    }
}

fn fit_description(description: &str, columns: usize, prefix: usize) -> String {
    let available = columns.saturating_sub(prefix);
    if description.chars().count() <= available {
        return description.into();
    }
    if available == 0 {
        return String::new();
    }
    let mut cut: String = description.chars().take(available - 1).collect();
    cut.push('…');
    cut
}

fn list_providers(connection: &Connection, json_output: bool) -> Result<u8> {
    let catalog = providers(connection)?;
    if json_output {
        write_json(&catalog)?;
        return Ok(0);
    }
    let rows = catalog
        .as_array()
        .ok_or("the API did not return a provider list")?;
    let ids: Vec<String> = rows.iter().map(provider_id).collect();
    let width = ids.iter().map(|id| id.chars().count()).max().unwrap_or(0);
    let columns = io::stdout().is_terminal().then(|| {
        crossterm::terminal::size().map_or(80, |(columns, _)| {
            if columns == 0 {
                80
            } else {
                usize::from(columns)
            }
        })
    });
    let mut groups: Vec<(String, Vec<usize>)> = Vec::new();
    let mut ungrouped = Vec::new();
    for (index, row) in rows.iter().enumerate() {
        if let Some(group) = row
            .get("group")
            .and_then(Value::as_str)
            .filter(|group| !group.is_empty())
        {
            if let Some((_, indexes)) = groups.iter_mut().find(|(name, _)| name == group) {
                indexes.push(index);
            } else {
                groups.push((group.to_owned(), vec![index]));
            }
        } else {
            ungrouped.push(index);
        }
    }
    if !ungrouped.is_empty() {
        groups.push(("Anything else".into(), ungrouped));
    }
    for (group, indexes) in groups {
        println!("{group}");
        for index in indexes {
            let id = ids.get(index).map_or("", String::as_str);
            let description = rows
                .get(index)
                .map_or_else(String::new, provider_description);
            let description = columns.map_or(description.clone(), |columns| {
                fit_description(&description, columns, 2 + width + 2)
            });
            let padding = " ".repeat(width.saturating_sub(id.chars().count()));
            println!("  {id}{padding}  {description}");
        }
    }
    println!();
    println!("Connect one: si connection add <service>");
    Ok(0)
}

fn resolve_service<'a>(catalog: &'a Value, word: &str) -> Result<&'a Value> {
    let rows = catalog
        .as_array()
        .ok_or("the API did not return a provider list")?;
    if let Some(row) = rows
        .iter()
        .find(|row| row.get("id").and_then(Value::as_str) == Some(word))
    {
        return Ok(row);
    }
    if let Some(row) = rows.iter().find(|row| {
        row.get("label")
            .and_then(Value::as_str)
            .is_some_and(|label| label.eq_ignore_ascii_case(word))
            || row
                .get("aliases")
                .and_then(Value::as_array)
                .is_some_and(|aliases| {
                    aliases.iter().any(|alias| {
                        alias
                            .as_str()
                            .is_some_and(|alias| alias.eq_ignore_ascii_case(word))
                    })
                })
    }) {
        return Ok(row);
    }
    let lowercase = word.to_lowercase();
    let suggestion = rows
        .iter()
        .filter_map(|row| row.get("id").and_then(Value::as_str))
        .filter_map(|id| {
            let candidate = id.to_lowercase();
            let distance = edit_distance(&lowercase, &candidate);
            (distance <= if lowercase.chars().count() < 5 { 1 } else { 2 }
                || candidate.starts_with(&lowercase)
                || lowercase.starts_with(&candidate))
            .then_some((distance, id))
        })
        .min_by_key(|(distance, _)| *distance)
        .map(|(_, id)| id);
    let message = match suggestion {
        Some(id) => format!("no service \"{word}\"; did you mean {id}?"),
        None => format!("no service \"{word}\""),
    };
    Err(crate::refusal(
        "invalid_arguments",
        message,
        "run si connection add to list the services, or si connection add mcp <url> for any MCP server",
        None,
    ))
}

fn edit_distance(left: &str, right: &str) -> usize {
    let right: Vec<char> = right.chars().collect();
    let mut previous: Vec<usize> = (0..=right.len()).collect();
    for (row, left_char) in left.chars().enumerate() {
        let mut current = vec![row + 1];
        for (column, right_char) in right.iter().enumerate() {
            let substitution = previous
                .get(column)
                .copied()
                .unwrap_or(column)
                .saturating_add(usize::from(left_char != *right_char));
            let deletion = previous
                .get(column + 1)
                .copied()
                .unwrap_or(column + 1)
                .saturating_add(1);
            let insertion = current.last().copied().unwrap_or(0).saturating_add(1);
            let value = substitution.min(deletion).min(insertion);
            current.push(value);
        }
        previous = current;
    }
    previous.last().copied().unwrap_or(0)
}

fn reject(provider: &str, flags: &[(&str, bool)]) -> Result<()> {
    let used: Vec<&str> = flags
        .iter()
        .filter_map(|(name, used)| used.then_some(*name))
        .collect();
    if used.is_empty() {
        return Ok(());
    }
    Err(usage(format!(
        "{provider} does not take {}; run si connection add --help",
        used.join(", ")
    )))
}

fn project_field(body: &mut Value, project: Option<&str>) {
    if let Some(project) = project {
        field(body, "project", json!(project));
    }
}

fn name_of(row: &Value, fallback: &str) -> String {
    row.get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .unwrap_or(fallback)
        .to_owned()
}

fn read_token(provider: &str) -> Result<String> {
    crate::read_stdin_secret(
        &format!(
            "pipe the token into standard input; it is never a command-line argument:\n  printf '%s' \"$TOKEN\" | si connection add {provider} --token-stdin"
        ),
        "the token from standard input is empty",
    )
}

/// The header name and value prefix of `--header`: `Authorization: Bearer` is the header `authorization` with the prefix `Bearer `.
fn token_header(value: &str) -> Result<(String, Option<String>)> {
    let value = value.trim();
    if value.is_empty() {
        return Err(usage(
            "--header needs a header name; run si connection add token --help",
        ));
    }
    let Some((name, rest)) = value.split_once(':') else {
        return Ok((value.to_ascii_lowercase(), None));
    };
    let name = name.trim().to_ascii_lowercase();
    if name.is_empty() {
        return Err(usage(
            "--header needs a header name; run si connection add token --help",
        ));
    }
    let rest = rest.trim();
    let prefix = (!rest.is_empty()).then(|| format!("{rest} "));
    Ok((name, prefix))
}

enum OAuthAppEndpoints<'a> {
    Issuer(&'a str),
    Urls {
        authorize_url: &'a str,
        token_url: &'a str,
    },
}

fn oauth_app_endpoints<'a>(
    issuer: Option<&'a str>,
    authorize_url: Option<&'a str>,
    token_url: Option<&'a str>,
) -> Result<OAuthAppEndpoints<'a>> {
    match (issuer, authorize_url, token_url) {
        (Some(issuer), None, None) if !issuer.is_empty() => Ok(OAuthAppEndpoints::Issuer(issuer)),
        (None, Some(authorize_url), Some(token_url))
            if !authorize_url.is_empty() && !token_url.is_empty() =>
        {
            Ok(OAuthAppEndpoints::Urls {
                authorize_url,
                token_url,
            })
        }
        _ => Err(usage(
            "give --issuer, or --authorize-url and --token-url; run si connection add oauth-app --help",
        )),
    }
}

fn registry_body(
    host: Option<&str>,
    username: Option<&str>,
    token_stdin: bool,
    role_arn: Option<&str>,
    key_file: Option<&str>,
) -> Result<Value> {
    let host = host
        .ok_or_else(|| usage("add --host with registry; run si connection add registry --help"))?;
    if let Some(username) =
        username.filter(|_| token_stdin && role_arn.is_none() && key_file.is_none())
    {
        let token = crate::read_stdin_secret(
            "pipe the registry token into standard input; it is never a command-line argument:\n  printf '%s' \"$TOKEN\" | si connection add registry --host ghcr.io --username octo --token-stdin",
            "the secret from standard input is empty",
        )?;
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "basic",
            "username": username,
            "token": token,
        }));
    }
    if let Some(role_arn) =
        role_arn.filter(|_| username.is_none() && !token_stdin && key_file.is_none())
    {
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "ecr",
            "role_arn": role_arn,
        }));
    }
    if let Some(key_file) =
        key_file.filter(|_| username.is_none() && !token_stdin && role_arn.is_none())
    {
        let key = if key_file == "-" {
            crate::read_stdin_secret(
                "pipe the service-account JSON key into standard input",
                "the secret from standard input is empty",
            )?
        } else {
            let text = std::fs::read_to_string(key_file)?;
            let key = text.trim().to_owned();
            if key.is_empty() {
                return Err(usage("the service-account JSON key file is empty"));
            }
            key
        };
        return Ok(json!({
            "provider": "registry",
            "host": host,
            "auth": "gcp",
            "key": key,
        }));
    }
    Err(usage(
        "give --username with --token-stdin, --role-arn, or --key-file; run si connection add registry --help",
    ))
}

/// How long a started flow can finish: the life of its signed state.
const FLOW_LIFE: Duration = Duration::from_secs(600);

fn poll_interval() -> Duration {
    if cfg!(debug_assertions) {
        Duration::from_millis(50)
    } else {
        Duration::from_secs(2)
    }
}

/// A connection answer once the flow finished: a direct row, or a redirect answer that waits for the approval.
fn created_answer(
    connection: &Connection,
    answer: &Value,
    json_output: bool,
    provider: &str,
    no_wait: bool,
    registry: bool,
    reconnect: Option<&str>,
) -> Result<u8> {
    if let Some(url) = answer.get("authorize_url").and_then(Value::as_str) {
        let id = answer
            .get("id")
            .and_then(Value::as_str)
            .ok_or("the API did not return a connection id")?;
        if json_output {
            write_json(answer)?;
            return Ok(0);
        }
        if no_wait {
            println!("{id}");
            println!("{url}");
            return Ok(0);
        }
        println!("{url}");
        auth::open_browser(url)?;
        eprintln!("waiting for the approval in the browser");
        let retry = match reconnect {
            Some(reference) => format!("run si connection reconnect {reference}"),
            None => format!("run si connection add {provider}"),
        };
        let row = wait_for(connection, id, provider, reconnect.is_some(), &retry)?;
        println!("connected {}", name_of(&row, provider));
        if reconnect.is_none() {
            print_next(&row, provider);
        }
        return Ok(0);
    }
    if json_output {
        write_json(answer)?;
    } else if registry {
        println!(
            "connected {} {} ({})",
            text(answer, "provider"),
            text(answer, "account"),
            text(answer, "id")
        );
    } else {
        println!("connected {}", name_of(answer, provider));
    }
    if !json_output && !no_wait && !registry && reconnect.is_none() {
        print_next(answer, provider);
    }
    Ok(0)
}

/// A value as one shell word: single quotes around it when a shell would read a character of it.
fn shell_word(value: &str) -> String {
    if value
        .chars()
        .all(|character| character.is_ascii_alphanumeric() || ":/._-".contains(character))
    {
        value.to_owned()
    } else {
        format!("'{}'", value.replace('\'', "'\\''"))
    }
}

fn print_next(answer: &Value, fallback: &str) {
    let name = name_of(answer, fallback);
    eprintln!("next:");
    eprintln!("  si connection attach <SVM> {name}");
    if let Some(url) = answer.get("url").and_then(Value::as_str) {
        eprintln!(
            "  claude mcp add --scope user --transport http {name} {}     (in the SVM)",
            shell_word(url)
        );
    }
}

/// Polls `GET /connections/:id` until the callback stored the connection (404 until then) or the flow expires.
fn wait_for(
    connection: &Connection,
    id: &str,
    provider: &str,
    require_active: bool,
    retry: &str,
) -> Result<Value> {
    let deadline = Instant::now() + FLOW_LIFE;
    let path = format!("/connections/{}", encode(id));
    loop {
        let response = connection.send(Method::GET, &path, vec![])?;
        if response.status() != reqwest::StatusCode::NOT_FOUND {
            let row: Value = auth::checked(response, "run si connection ls")?.body_json()?;
            if require_active && row.get("status").and_then(Value::as_str) == Some("reconnect") {
                // The old row stays until the reconnect finishes.
            } else {
                return Ok(row);
            }
        }
        if Instant::now() >= deadline {
            return Err(format!(
                "the {provider} approval did not finish within 10 minutes; {retry}"
            )
            .into());
        }
        std::thread::sleep(poll_interval());
    }
}

fn pending_key(connection: &Connection, project: Option<&str>) -> String {
    format!("{}|{}", connection.base, project.unwrap_or(""))
}

/// Lists the repositories that a GitHub connection reaches. A failure is a notice: the connection itself was shown.
fn print_repositories(connection: &Connection, reference: &str) -> Result<()> {
    let path = connection.scoped(&format!("/connections/{}/repositories", encode(reference)));
    let response = connection.send(Method::GET, &path, vec![])?;
    // An API from before this route answers 404.
    if response.status() == reqwest::StatusCode::NOT_FOUND {
        return Ok(());
    }
    if !response.status().is_success() {
        eprintln!("could not read the repositories from GitHub; try again in a moment");
        return Ok(());
    }
    let answer: Value = response.body_json()?;
    println!("repositories:");
    for name in answer
        .get("repositories")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
    {
        println!("  {name}");
    }
    Ok(())
}

/// Shows the Tailscale setup or stores it for a later `--client-id`, then finishes it in the same call when the id is known.
fn tailscale_flow(
    connection: &Connection,
    answer: &Value,
    json_output: bool,
    client_id: Option<&str>,
    project: Option<&str>,
    fallback_tag: &str,
    reconnect: bool,
) -> Result<u8> {
    let setup = answer
        .get("setup")
        .cloned()
        .ok_or("the API did not return the Tailscale setup")?;
    let id = answer
        .get("id")
        .and_then(Value::as_str)
        .ok_or("the API did not return a connection id")?;
    let tag = setup
        .get("tag")
        .and_then(Value::as_str)
        .filter(|tag| !tag.is_empty())
        .unwrap_or(fallback_tag);
    let key = pending_key(connection, project);
    set_pending_tailscale(&key, id, tag)?;
    if let Some(client_id) = client_id {
        return finish_tailscale(connection, &key, id, tag, client_id, json_output, reconnect);
    }
    let interactive = io::stdin().is_terminal() && io::stderr().is_terminal() && !json_output;
    if !interactive {
        write_json(&setup)?;
        return Ok(0);
    }
    println!("Add an OpenID Connect credential in Tailscale:");
    println!("  {}", text(&setup, "url"));
    println!();
    println!("  {:<8} {}", "issuer", text(&setup, "issuer"));
    println!("  {:<8} {}", "subject", text(&setup, "subject"));
    let scope = setup.get("scope").and_then(Value::as_str).unwrap_or("-");
    let scope = if scope == "auth_keys" {
        "Auth Keys, Write"
    } else {
        scope
    };
    println!("  {:<8} {scope}", "scope");
    println!("  {:<8} {}", "tag", text(&setup, "tag"));
    println!();
    eprint!("Client ID: ");
    io::stderr().flush()?;
    let mut line = String::new();
    io::stdin().read_line(&mut line)?;
    let client_id = line.trim();
    if client_id.is_empty() {
        return Err(usage(
            "enter the Client ID from Tailscale, or pass --client-id; run si connection add tailscale --help",
        ));
    }
    finish_tailscale(connection, &key, id, tag, client_id, json_output, reconnect)
}

fn finish_tailscale(
    connection: &Connection,
    key: &str,
    id: &str,
    tag: &str,
    client_id: &str,
    json_output: bool,
    reconnect: bool,
) -> Result<u8> {
    let body = json!({"client_id": client_id, "tag": tag});
    let answer: Value = auth::checked(
        connection.send_json(
            Method::POST,
            &format!("/connections/{}/finish", encode(id)),
            &body,
        )?,
        &format!("run si connection add tailscale --client-id {client_id}"),
    )?
    .body_json()?;
    clear_pending_tailscale(key)?;
    if json_output {
        write_json(&answer)?;
    } else {
        println!("connected {}", name_of(&answer, "tailscale"));
        if !reconnect {
            print_next(&answer, "tailscale");
        }
    }
    Ok(0)
}
