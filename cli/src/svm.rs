//! The SVM commands: `si svm create`, `si svm ls`, `si svm default`, `si svm rm`, `si svm toolsets` and the rest of `si svm`.

use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{
        Connection, ResolvedSvm, address_label, encode, is_svm_id, svm_id, svm_label, svm_rows,
    },
    commands::{SvmCommand, confirm_delete, delete_json},
    config::{clear_default_svm, set_default_svm},
    json::{amount, field, now_ms, rfc3339_ms, table, text, timestamp, write_json},
    ports::duration_seconds,
    resources, state, usage,
};
use reqwest::Method;
use serde::Deserialize;
use serde_json::{Value, json};
use std::io::{self, IsTerminal};

/// Runs `si svm create`, `si svm ls` and `si svm rm`, and returns the process exit code.
fn svms(command: &SvmCommand, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    if let SvmCommand::Ls { label } = command {
        return print_svms(&svm_rows(&connection, label)?, json_output);
    }
    let mut rm_record = None;
    let mut used_default_profile: Option<String> = None;
    let (method, path, body, hint) = match command {
        SvmCommand::Create {
            name,
            compute,
            size,
            sleep,
            ssh_keys,
            image,
            dockerfile,
            context,
            target,
            build_arg,
            engine,
            archive,
            registry,
            snapshot,
            fork,
            email,
            allow_sender,
            profile,
            no_profile,
            env,
            egress_filter,
            allow_domain,
            inject,
            inject_rule,
            connect,
            make_default: _,
            ttl,
            get_or_create,
            label,
            toolsets,
        } => {
            if fork.is_some() && !ssh_keys.is_empty() {
                return Err(refusal(
                    "ssh_keys_fork",
                    "A fork keeps the keys of its source.",
                ));
            }
            let dedicated = compute == "dedicated";
            let memory_mib = size.unwrap_or(if dedicated {
                resources::DEDICATED_SIZE_DEFAULT_MIB
            } else {
                resources::SIZE_DEFAULT_MIB
            });
            if dedicated && !resources::dedicated_size_mib(memory_mib) {
                return Err(refusal("invalid_memory", "The memory is not valid."));
            }
            let mut body = json!({"compute_mode": compute, "memory_mib": memory_mib});
            if let Some(sleep) = sleep {
                field(&mut body, "sleep", policy_body(sleep)?);
            }
            if !ssh_keys.is_empty() {
                field(
                    &mut body,
                    "ssh_keys",
                    crate::ssh_keys::selection(&connection, ssh_keys)?,
                );
            }
            let started = std::time::Instant::now();
            let snapshot_ref: Option<String> =
                if image.is_some() || dockerfile.is_some() || archive.is_some() {
                    let progress = if json_output {
                        crate::images::Progress::disabled()
                    } else {
                        crate::images::Progress::new()
                    };
                    let request = crate::images::ImageRequest {
                        image: image.as_deref(),
                        dockerfile: dockerfile.as_deref(),
                        context: context.as_deref(),
                        target: target.as_deref(),
                        build_args: build_arg,
                        engine: engine.as_deref(),
                        registry: registry.as_deref(),
                        archive: archive.as_deref(),
                    };
                    let mut prepared =
                        crate::images::prepare_source(&connection, &request, &progress)?;
                    let mut initial = crate::images::create_source_snapshot(
                        &connection,
                        &mut prepared,
                        None,
                        &progress,
                    )?;
                    crate::images::announce(&progress, prepared.announcement.as_ref(), &initial)?;
                    let outcome = loop {
                        let next = format!(
                            "si svm create{} --snapshot {}",
                            name.as_ref()
                                .map_or_else(String::new, |name| format!(" --name {name}")),
                            crate::images::snapshot_name(&initial)
                        );
                        match crate::images::wait_snapshot(
                            &connection,
                            initial,
                            crate::images::SHORTCUT_WAIT,
                            &progress,
                            started,
                            Some(&next),
                            Some("si svm snapshot ls"),
                        ) {
                            Ok(outcome) => break outcome,
                            Err(error) => {
                                initial = crate::images::fallback_snapshot(
                                    &connection,
                                    &mut prepared,
                                    None,
                                    error,
                                    &progress,
                                )?;
                            }
                        }
                    };
                    match outcome {
                        crate::images::WaitOutcome::Ready(record) => {
                            Some(crate::images::snapshot_name(&record))
                        }
                        crate::images::WaitOutcome::Interrupted => return Ok(130),
                    }
                } else {
                    snapshot.clone()
                };
            let mut settings = crate::profiles::env_object(env)?;
            if let Some(project) = project {
                field(&mut body, "project", json!(project));
            }
            if let Some(name) = name {
                field(&mut body, "name", json!(name));
            }
            if !label.is_empty() {
                let mut labels = serde_json::Map::new();
                for label in label {
                    let (key, value) = crate::client::label_pair(label, "si svm create --help")?;
                    labels.insert(key.into(), json!(value));
                }
                field(&mut body, "labels", serde_json::Value::Object(labels));
            }
            if let Some(ttl) = ttl {
                field(&mut body, "ttl_s", json!(crate::ports::ttl_seconds(ttl)?));
            }
            if *get_or_create {
                field(&mut body, "get_or_create", json!(true));
            }
            if let Some(toolsets) = toolsets {
                field(&mut body, "toolsets", toolsets_selection(toolsets));
            }
            if let Some(snapshot) = &snapshot_ref {
                field(&mut body, "snapshot", json!(snapshot));
            }
            if let Some(fork) = fork {
                field(&mut body, "fork_of", json!(fork));
            }
            if let Some(profile) = profile {
                field(&mut body, "profile_id", json!(profile));
            } else if !*no_profile
                && let Some((id, profile_name)) =
                    crate::profiles::default_profile(&connection, project)?
            {
                field(&mut body, "profile_id", json!(id));
                used_default_profile = Some(profile_name);
            }
            if *email || !allow_sender.is_empty() {
                let mut inbox = json!({"enabled": true});
                if !allow_sender.is_empty() {
                    field(&mut inbox, "allowed_senders", json!(allow_sender));
                }
                field(&mut body, "inbox", inbox);
            }
            if *egress_filter || !allow_domain.is_empty() {
                let mut egress = json!({});
                if *egress_filter {
                    field(&mut egress, "filtering", json!(true));
                }
                if !allow_domain.is_empty() {
                    field(&mut egress, "allowed_domains", json!(allow_domain));
                }
                field(&mut body, "egress", egress);
            }
            if !inject.is_empty() || !inject_rule.is_empty() {
                let injections = crate::secrets::injection_rules(&connection, inject, inject_rule)?;
                field(&mut body, "secret_injections", injections.rules);
                for (name, value) in injections.env {
                    settings.entry(name).or_insert_with(|| json!(value));
                }
            }
            if !connect.is_empty() {
                field(&mut body, "connections", json!(connect));
            }
            if !settings.is_empty() {
                field(&mut body, "env", json!(settings));
            }
            let hint = if snapshot_ref.is_some() || fork.is_some() {
                "run si svm snapshot ls"
            } else {
                "choose another name, then run si svm ls"
            };
            (Method::POST, "/svms".into(), Some(body), hint)
        }
        SvmCommand::Rm { svm, yes } => {
            // A delete never picks the only SVM by itself: it needs a name or the default the user chose.
            if svm.is_none() && connection.default_svm.is_empty() {
                return Err(usage("name the SVM to delete: si svm rm <svm>"));
            }
            let reference = connection.reference(svm.as_deref())?;
            if !confirm_delete(*yes, &format!("Delete SVM {reference} and its disk? [y/N]"))? {
                return Ok(1);
            }
            let resolved = connection.resolve(&reference)?;
            let name = resolved.label;
            let display = name.clone().unwrap_or(reference);
            let id = resolved.id;
            rm_record = Some((display, name));
            (
                Method::DELETE,
                format!("/svms/{}", encode(&id)),
                None,
                "run si svm ls",
            )
        }
        SvmCommand::Ls { .. }
        | SvmCommand::Get { .. }
        | SvmCommand::Activity { .. }
        | SvmCommand::Default { .. }
        | SvmCommand::Shell { .. }
        | SvmCommand::Exec(_)
        | SvmCommand::Cp { .. }
        | SvmCommand::Start { .. }
        | SvmCommand::Stop { .. }
        | SvmCommand::Pause { .. }
        | SvmCommand::Wait { .. }
        | SvmCommand::Sleep { .. }
        | SvmCommand::Toolsets { .. }
        | SvmCommand::Desktop { .. }
        | SvmCommand::Port { .. }
        | SvmCommand::Job { .. }
        | SvmCommand::Agent { .. }
        | SvmCommand::Service { .. }
        | SvmCommand::Terminal { .. }
        | SvmCommand::Schedule { .. }
        | SvmCommand::Inbox { .. }
        | SvmCommand::Snapshot { .. }
        | SvmCommand::Grant { .. } => return Err("unknown SVM command".into()),
    };
    let response = auth::request(
        &connection.client,
        &method,
        &connection.base,
        connection.svm_resource.as_deref(),
        &path,
        body.as_ref(),
    )?;
    let response = auth::checked(response, hint)?;
    if let SvmCommand::Rm { .. } = command {
        let id = path.rsplit('/').next().ok_or("missing SVM id")?;
        connection.forget_svm_names(id)?;
        clear_default_svm(id)?;
        if json_output {
            let name = rm_record.as_ref().and_then(|(_, name)| name.as_deref());
            write_json(&delete_json(id, name))?;
        } else {
            let display = rm_record
                .as_ref()
                .map_or(id, |(display, _)| display.as_str());
            eprintln!("deleted SVM \"{display}\" and its disk");
        }
        return Ok(0);
    }
    let mut body: Value = response.body_json()?;
    connection.remember_record(&body)?;
    if let Some(profile_name) = &used_default_profile {
        eprintln!("from profile {profile_name}");
    }
    if matches!(
        command,
        SvmCommand::Create {
            make_default: true,
            ..
        }
    ) {
        let id = body
            .get("id")
            .and_then(Value::as_str)
            .ok_or("the API did not name the id of the new SVM; run si svm ls")?;
        set_default_svm(id)?;
        field(&mut body, "default", json!(true));
    }
    if json_output {
        write_json(&body)?;
    } else if let SvmCommand::Create { make_default, .. } = command {
        let label = svm_label(&body);
        println!("{label}");
        if *make_default {
            eprintln!("{label} is the default SVM");
        } else if !json_output && io::stdout().is_terminal() {
            eprintln!("next: si svm default {label} makes it the default for later commands");
        }
    } else {
        println!("{}", text(&body, "state"));
    }
    Ok(0)
}

/// `si svm default`: set, print or clear the SVM that commands use when they name none.
fn default_svm(
    svm: Option<&str>,
    clear: bool,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::api(project)?;
    if clear {
        if !connection.default_svm.is_empty() {
            clear_default_svm(&connection.default_svm)?;
        }
        if json_output {
            write_json(&json!({"default": null}))?;
        }
        return Ok(0);
    }
    if let Some(svm) = svm {
        let resolved = connection.resolve(svm)?;
        set_default_svm(&resolved.id)?;
        let label = resolved.label.unwrap_or(resolved.id);
        if json_output {
            write_json(&json!({"default": label}))?;
        } else {
            println!("{label}");
        }
        return Ok(0);
    }
    if connection.default_svm.is_empty() {
        if io::stdin().is_terminal() && io::stderr().is_terminal() {
            let Some(resolved) = choose_svm(&connection, json_output)? else {
                return Ok(130);
            };
            set_default_svm(&resolved.id)?;
            let label = resolved.label.unwrap_or(resolved.id);
            if json_output {
                write_json(&json!({"default": label}))?;
            } else {
                println!("{label}");
            }
            return Ok(0);
        }
        return Err(crate::refusal(
            "invalid_arguments",
            "No default SVM is set.",
            "Name one: si svm default <svm>.",
            Some("si svm ls".to_owned()),
        ));
    }
    let label = if is_svm_id(&connection.default_svm) {
        let record = connection.record(&connection.default_svm)?;
        svm_label(&record)
    } else {
        connection.default_svm.clone()
    };
    if json_output {
        write_json(&json!({"default": label}))?;
    } else {
        println!("{label}");
    }
    Ok(0)
}

/// The SVM of `si svm default` without a name: the only one, or the choice of the picker.
fn choose_svm(connection: &Connection, json_output: bool) -> Result<Option<ResolvedSvm>> {
    let rows = svm_rows(connection, &[])?;
    match rows.as_slice() {
        [] => Err(usage("no SVM yet; run si svm create")),
        [row] => Ok(Some(ResolvedSvm {
            id: svm_id(row)?,
            label: Some(svm_label(row)),
        })),
        _ if json_output || !(io::stdin().is_terminal() && io::stderr().is_terminal()) => {
            Err(usage("several SVMs; name one with si svm default <svm>"))
        }
        rows => pick_svm(rows),
    }
}

/// The picker of `si svm default` without a name: one option per SVM, in the order of `si svm ls`.
fn pick_svm(rows: &[Value]) -> Result<Option<ResolvedSvm>> {
    let options = rows
        .iter()
        .map(|row| {
            format!(
                "{} {} {}",
                text(row, "name"),
                text(row, "id"),
                text(row, "state")
            )
        })
        .collect::<Vec<_>>();
    match inquire::Select::new("Default SVM", options.clone())
        .without_filtering()
        .prompt()
    {
        Ok(choice) => {
            let row = options
                .iter()
                .position(|option| *option == choice)
                .and_then(|index| rows.get(index))
                .ok_or("the picker returned an SVM outside the list; run si svm default <svm>")?;
            Ok(Some(ResolvedSvm {
                id: svm_id(row)?,
                label: Some(svm_label(row)),
            }))
        }
        Err(
            inquire::InquireError::OperationCanceled | inquire::InquireError::OperationInterrupted,
        ) => Ok(None),
        Err(error) => Err(error.into()),
    }
}

/// `si svm toolsets`: the catalog, or the toolsets of an SVM that the next boot takes.
pub(super) fn toolsets(
    svm: Option<&str>,
    names: Option<&str>,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::api(project)?;
    let Some(svm) = svm else {
        if names.is_some() {
            return Err(usage(
                "name the SVM whose toolsets to change; run si svm toolsets --help",
            ));
        }
        let catalog: Value = auth::checked(
            connection.send(Method::GET, "/toolsets", vec![])?,
            "run si login",
        )?
        .body_json()?;
        if json_output {
            write_json(&catalog)?;
            return Ok(0);
        }
        let items = catalog
            .get("items")
            .and_then(Value::as_array)
            .ok_or("the API did not return a toolset catalog")?;
        for item in items {
            let requires =
                item.get("requires")
                    .and_then(Value::as_array)
                    .map_or_else(String::new, |names| {
                        names
                            .iter()
                            .filter_map(Value::as_str)
                            .collect::<Vec<_>>()
                            .join(", ")
                    });
            let needs = if requires.is_empty() {
                String::new()
            } else {
                format!(" (needs {requires})")
            };
            println!(
                "{}  {}{}",
                text(item, "name"),
                text(item, "includes"),
                needs
            );
        }
        return Ok(0);
    };
    let Some(names) = names else {
        return Err(usage("give all, none or names; run si svm toolsets --help"));
    };
    let path = connection.scoped(&format!("/svms/{}", encode(svm)));
    let machine: Value = auth::checked(
        connection.send_json(
            Method::PATCH,
            &path,
            &json!({ "toolsets": toolsets_selection(names) }),
        )?,
        "run si svm toolsets --help",
    )?
    .body_json()?;
    connection.remember_record(&machine)?;
    if json_output {
        write_json(&machine)?;
    } else {
        println!(
            "toolsets saved; they apply at the next restart (si svm stop {})",
            svm_label(&machine)
        );
    }
    Ok(0)
}

/// The toolsets of `--toolsets` and `si svm toolsets`: `all` is `full`, `none` is `minimal`, else the names.
fn toolsets_selection(value: &str) -> Value {
    match value {
        "all" => json!("full"),
        "none" => json!("minimal"),
        names => json!(toolset_names(names)),
    }
}

/// The refusal that the API would answer, with its catalog sentence and code, without a request.
fn refusal(code: &str, message: &str) -> Box<dyn std::error::Error> {
    auth::error_of(&json!({ "error": message, "code": code }).to_string(), "")
}

/// The comma-separated toolsets of `--toolsets` as the names of a create or settings body.
pub(crate) fn toolset_names(value: &str) -> Vec<String> {
    value
        .split(',')
        .map(str::trim)
        .filter(|name| !name.is_empty())
        .map(String::from)
        .collect()
}

/// One line per SVM, or the whole rows as JSON.
fn print_svms(rows: &[Value], json_output: bool) -> Result<u8> {
    if json_output {
        write_json(&Value::Array(rows.to_vec()))?;
        return Ok(0);
    }
    if rows.is_empty() {
        eprintln!("no SVMs; run si svm create");
    } else {
        table(
            &[
                "name",
                "state",
                "compute mode",
                "size",
                "cpu",
                "created",
                "address",
            ],
            rows.iter()
                .map(|row| {
                    vec![
                        svm_label(row),
                        text(row, "state"),
                        text(row, "compute_mode"),
                        amount(row, "memory_mib", resources::memory_text),
                        amount(row, "cpu_millis", resources::cpu_text),
                        timestamp(row.get("created_ms").and_then(Value::as_i64).unwrap_or(0)),
                        address_label(row),
                    ]
                })
                .collect(),
        )?;
    }
    Ok(0)
}

/// The SVM and the id of a nested resource: one value names the resource of the default SVM, two name both.
pub(super) fn svm_and_value<'a>(
    svm: Option<&'a str>,
    value: Option<&'a str>,
    missing: &str,
    hint: &str,
) -> Result<(Option<&'a str>, &'a str)> {
    match (svm, value) {
        (Some(svm), Some(value)) => Ok((Some(svm), value)),
        (Some(value), None) | (None, Some(value)) => Ok((None, value)),
        (None, None) => Err(usage(format!("{missing}; {hint}"))),
    }
}

/// Runs one `si svm` command and returns the process exit code.
pub(super) fn run(command: &SvmCommand, json_output: bool, project: Option<&str>) -> Result<u8> {
    match command {
        SvmCommand::Create { .. } | SvmCommand::Ls { .. } | SvmCommand::Rm { .. } => {
            svms(command, json_output, project)
        }
        SvmCommand::Get { svm } => get_svm(svm.as_deref(), json_output, project),
        SvmCommand::Activity {
            svm,
            from,
            to,
            usage,
        } => activity(
            &Connection::api(project)?,
            svm.as_deref(),
            from.as_deref().unwrap_or("1h"),
            to.as_deref().unwrap_or("0s"),
            *usage,
            json_output,
        ),
        SvmCommand::Default { svm, clear } => {
            default_svm(svm.as_deref(), *clear, json_output, project)
        }
        SvmCommand::Shell {
            svm,
            name,
            program,
            keep_awake,
        } => match program {
            Some(program) => {
                crate::terminal::open(svm.as_deref(), program, &[], project, *keep_awake)
            }
            None => crate::terminal::shell(svm.as_deref(), name.as_deref(), *keep_awake, project),
        },
        SvmCommand::Exec(execution) => crate::exec::run(execution, project),
        SvmCommand::Cp {
            source,
            destination,
            recursive,
            gitignore,
        } => crate::copy::run(source, destination, *recursive, *gitignore, project),
        SvmCommand::Toolsets {
            svm,
            toolsets: names,
        } => toolsets(svm.as_deref(), names.as_deref(), json_output, project),
        SvmCommand::Port { command } => crate::ports::run(command, json_output, project),
        SvmCommand::Job { command } => crate::job::run(command, json_output, project),
        SvmCommand::Agent { command } => crate::agents::run(command, json_output, project),
        SvmCommand::Snapshot { command } => crate::snapshots::run(command, json_output, project),
        SvmCommand::Start { svm } => power("start", svm.as_deref(), json_output, project),
        SvmCommand::Stop { svm } => power("stop", svm.as_deref(), json_output, project),
        SvmCommand::Pause { svm } => power("pause", svm.as_deref(), json_output, project),
        SvmCommand::Wait {
            svm,
            state,
            generation,
            timeout,
        } => {
            wait(
                &Connection::api(project)?,
                svm.as_deref(),
                state,
                *generation,
                *timeout,
                json_output,
            )?;
            Ok(0)
        }
        SvmCommand::Sleep { svm, mode } => {
            sleep(
                &Connection::api(project)?,
                svm,
                mode.as_deref(),
                json_output,
            )?;
            Ok(0)
        }
        SvmCommand::Desktop { svm } => desktop(svm.as_deref(), json_output, project),
        SvmCommand::Service { svm, command } => {
            crate::service::run(svm.as_deref(), command, json_output, project)
        }
        SvmCommand::Terminal { svm, command } => {
            crate::terminal::command(svm.as_deref(), command, json_output, project)
        }
        SvmCommand::Schedule { command } => crate::schedule::run(command, json_output, project),
        SvmCommand::Inbox { svm, command } => {
            crate::inbox::run(svm.as_deref(), command.as_ref(), json_output, project)
        }
        SvmCommand::Grant { command } => crate::grants::run(command, json_output, project),
    }
}

/// Prints the activity of an SVM, oldest first.
fn activity(
    connection: &Connection,
    svm: Option<&str>,
    from: &str,
    to: &str,
    usage: bool,
    json_output: bool,
) -> Result<u8> {
    let reference = connection.reference(svm)?;
    let from = crate::audit::time_milliseconds(from, "--from")?;
    let to = crate::audit::time_milliseconds(to, "--to")?;
    let mut items = Vec::new();
    let mut cursor: Option<String> = None;
    loop {
        let mut query = url::form_urlencoded::Serializer::new(String::new());
        query.append_pair("from", &from.to_string());
        query.append_pair("to", &to.to_string());
        query.append_pair("limit", "500");
        if let Some(cursor) = &cursor {
            query.append_pair("cursor", cursor);
        }
        let path = connection.scoped(&format!(
            "/svms/{}/activity?{}",
            encode(&reference),
            query.finish()
        ));
        let page: Value = auth::checked(
            connection.send(Method::GET, &path, vec![])?,
            "run si svm ls",
        )?
        .body_json()?;
        let rows = page
            .get("items")
            .and_then(Value::as_array)
            .ok_or("the API did not return an activity page")?;
        items.extend(rows.iter().cloned());
        match page.get("next_cursor").and_then(Value::as_str) {
            Some(next) => cursor = Some(next.into()),
            None => break,
        }
    }
    items.reverse();
    if json_output {
        write_json(&Value::Array(items))?;
        return Ok(0);
    }
    if usage {
        if items.is_empty() {
            eprintln!("no activity in this time");
        } else {
            table(
                &["time", "cpu", "memory", "disk"],
                items
                    .iter()
                    .map(|item| {
                        vec![
                            timestamp(item.get("at_ms").and_then(Value::as_i64).unwrap_or(0)),
                            usage_cpu(item),
                            usage_gib(item, "memory_mib"),
                            usage_gib(item, "disk_mib"),
                        ]
                    })
                    .collect(),
            )?;
        }
    } else {
        let rows = activity_rows(&items);
        if rows.is_empty() {
            eprintln!("no activity in this time");
        } else {
            table(&["time", "activity", "details"], rows)?;
        }
    }
    Ok(0)
}

/// The events and hosts of each minute in the order they happened, then the count of the hosts that the minute does not list.
fn activity_rows(items: &[Value]) -> Vec<Vec<String>> {
    let list = |item: &Value, field: &str| -> Vec<Value> {
        item.get(field)
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default()
    };
    let time = |value: &Value, field: &str| value.get(field).and_then(Value::as_i64).unwrap_or(0);
    let mut rows = Vec::new();
    for item in items {
        let mut minute: Vec<(i64, String, String)> = Vec::new();
        for event in list(item, "events") {
            let reason = event
                .get("reason")
                .and_then(Value::as_str)
                .map_or_else(|| "-".into(), |reason| reason.replace('_', " "));
            minute.push((time(&event, "at_ms"), text(&event, "type"), reason));
        }
        for host in list(item, "hosts") {
            minute.push((
                time(&host, "first_ms"),
                text(&host, "name"),
                host_details(&host),
            ));
        }
        minute.sort_by_key(|row| row.0);
        let more = item.get("more_hosts").and_then(Value::as_u64).unwrap_or(0);
        if more > 0 {
            let plural = if more == 1 { "" } else { "s" };
            minute.push((
                time(item, "at_ms"),
                format!("{more} more host{plural}"),
                "not listed".into(),
            ));
        }
        rows.extend(
            minute
                .into_iter()
                .map(|(at, activity, details)| vec![timestamp(at), activity, details]),
        );
    }
    rows
}

fn host_details(host: &Value) -> String {
    let connections = host.get("connections").and_then(Value::as_u64).unwrap_or(0);
    let blocked = host.get("blocked").and_then(Value::as_u64).unwrap_or(0);
    let mut parts = Vec::new();
    if connections > 0 {
        let plural = if connections == 1 { "" } else { "s" };
        parts.push(format!("{connections} connection{plural}"));
    }
    if blocked > 0 {
        parts.push(format!("{blocked} blocked"));
    }
    if parts.is_empty() {
        "looked up".into()
    } else {
        parts.join(", ")
    }
}

#[expect(clippy::cast_precision_loss, reason = "a CPU count reads as a decimal")]
fn usage_cpu(item: &Value) -> String {
    item.get("cpu_millis").and_then(Value::as_u64).map_or_else(
        || "-".into(),
        |millis| format!("{:.2}", millis as f64 / 1000.0),
    )
}

#[expect(clippy::cast_precision_loss, reason = "a size reads as a decimal")]
fn usage_gib(item: &Value, field: &str) -> String {
    item.get(field).and_then(Value::as_u64).map_or_else(
        || "-".into(),
        |mib| format!("{:.1} GiB", mib as f64 / 1024.0),
    )
}

/// Wakes, stops or pauses an SVM and prints its observed state.
fn power(action: &str, svm: Option<&str>, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    let reference = connection.reference(svm)?;
    let body: Value = connection
        .checked(
            Method::POST,
            &connection.scoped(&format!("/svms/{}/{action}", encode(&reference))),
            vec![],
        )?
        .body_json()?;
    if json_output {
        write_json(&body)?;
    } else {
        println!("{}", text(&body, "state"));
    }
    Ok(0)
}

/// The noVNC page of the SVM's desktop: the agent starts the desktop on the first connection to port 6080.
fn desktop(svm: Option<&str>, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    let (id, host) = connection.svm_host(&connection.reference(svm)?)?;
    let url = format!("https://6080-{host}/vnc.html?autoconnect=1&resize=remote");
    if json_output {
        write_json(&json!({"id": id, "url": url}))?;
    } else {
        println!("{url}");
    }
    Ok(0)
}

/// Shows the sleep policy of an SVM, or puts `auto`, `off` or a timer with its duration.
fn sleep(connection: &Connection, svm: &str, mode: Option<&str>, json_output: bool) -> Result<()> {
    let reference = encode(svm);
    let policy = match mode {
        None => {
            let machine: Value = auth::checked(
                connection.send(
                    Method::GET,
                    &connection.scoped(&format!("/svms/{reference}")),
                    vec![],
                )?,
                "run si svm ls",
            )?
            .body_json()?;
            connection.remember_record(&machine)?;
            machine
                .get("sleep")
                .cloned()
                .ok_or("the API did not return a sleep policy; run si svm ls")?
        }
        Some(mode) => put(connection, &reference, &policy_body(mode)?)?,
    };
    if json_output {
        write_json(&policy)?;
    } else {
        println!("{}", policy_text(&policy)?);
    }
    Ok(())
}

/// The sleep policy of one `--sleep` or `si svm sleep` value: `auto`, `off` or a timer duration such as `30m`.
pub(super) fn policy_body(value: &str) -> Result<Value> {
    match value {
        "auto" => Ok(json!({ "mode": "auto" })),
        "off" => Ok(json!({ "mode": "off" })),
        duration => Ok(json!({
            "mode": "timer",
            "after_s": duration_seconds(duration, "the sleep duration")?
        })),
    }
}

/// `PUT /svms/:ref/sleep`: the stored policy, applied at once.
fn put(connection: &Connection, reference: &str, body: &Value) -> Result<Value> {
    auth::checked(
        connection.send_json(
            Method::PUT,
            &connection.scoped(&format!("/svms/{reference}/sleep")),
            body,
        )?,
        "run si svm sleep --help",
    )?
    .body_json()
}

/// `GET /svms/:ref/wait`: holds until the SVM reports the state of the generation.
fn wait(
    connection: &Connection,
    svm: Option<&str>,
    state: &str,
    generation: u64,
    timeout: Option<u64>,
    json_output: bool,
) -> Result<()> {
    let reference = connection.reference(svm)?;
    let mut query = url::form_urlencoded::Serializer::new(String::new());
    query.append_pair("state", state);
    query.append_pair("generation", &generation.to_string());
    if let Some(timeout) = timeout {
        query.append_pair("timeout_s", &timeout.to_string());
    }
    let path = connection.scoped(&format!(
        "/svms/{}/wait?{}",
        encode(&reference),
        query.finish()
    ));
    let machine: Value = auth::checked(
        connection.send(Method::GET, &path, vec![])?,
        "run si svm ls",
    )?
    .body_json()?;
    connection.remember_record(&machine)?;
    if json_output {
        write_json(&machine)?;
    } else {
        println!("{}", text(&machine, "state"));
    }
    Ok(())
}

/// One policy as a line: `auto`, `off`, or `timer 30m`.
fn policy_text(policy: &Value) -> Result<String> {
    match policy.get("mode").and_then(Value::as_str) {
        Some("auto") => Ok("auto".into()),
        Some("off") => Ok("off".into()),
        Some("timer") => {
            let seconds = policy
                .get("after_s")
                .and_then(Value::as_u64)
                .ok_or("the API did not return the timer duration")?;
            Ok(format!("timer {}", duration_text(seconds)))
        }
        _ => Err("the API did not return a sleep policy".into()),
    }
}

/// A duration in seconds as the shortest whole unit: `1h`, `30m` or `45s`.
fn duration_text(seconds: u64) -> String {
    if seconds >= 3600 && seconds.is_multiple_of(3600) {
        format!("{}h", seconds / 3600)
    } else if seconds >= 60 && seconds.is_multiple_of(60) {
        format!("{}m", seconds / 60)
    } else {
        format!("{seconds}s")
    }
}

#[derive(Deserialize)]
struct SelfCache {
    checked_ms: u64,
    record: Value,
}

enum FetchedDetail {
    Live(Value),
    Cached(SelfCache, String),
}

/// `si svm get`: the facts of one SVM, with an hour-old fallback of this SVM when the API is unreachable.
fn get_svm(svm: Option<&str>, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    let reference = connection.target_reference(svm)?;
    let is_self = reference == "self";
    let inside = connection.inside_svm()?;
    let path = connection.svm_endpoint(&reference, "");
    let fetched = match connection.send(Method::GET, &path, vec![]) {
        Ok(response) if response.status().is_server_error() => {
            let reason = format!("HTTP {}", response.status().as_u16());
            if is_self && let Some(cache) = fresh_self_cache() {
                FetchedDetail::Cached(cache, reason)
            } else {
                let response = connection.checked_response(response, "run si svm ls")?;
                FetchedDetail::Live(response.body_json()?)
            }
        }
        Ok(response) => {
            let response = connection.checked_response(response, "run si svm ls")?;
            FetchedDetail::Live(response.body_json()?)
        }
        Err(error) => {
            if is_self && let Some(cache) = fresh_self_cache() {
                FetchedDetail::Cached(cache, one_line_reason(&error.to_string()))
            } else {
                return Err(error);
            }
        }
    };
    match fetched {
        FetchedDetail::Live(record) => {
            let checked_ms = now_ms();
            if is_self {
                save_self_cache(checked_ms, &record)?;
            }
            if json_output {
                write_json(&record)?;
            } else {
                let checked = format!("{} (live)", rfc3339_ms(millis_to_i64(checked_ms)));
                print_detail(&record, &checked, inside, svm.is_some())?;
            }
        }
        FetchedDetail::Cached(cache, reason) => {
            let time = rfc3339_ms(millis_to_i64(cache.checked_ms));
            if json_output {
                write_json(&cache.record)?;
                eprintln!("warning: cached at {time}; API unreachable: {reason}");
            } else {
                let checked = format!("{time} (cached, API unreachable: {reason})");
                print_detail(&cache.record, &checked, inside, svm.is_some())?;
            }
        }
    }
    Ok(0)
}

fn millis_to_i64(milliseconds: u64) -> i64 {
    i64::try_from(milliseconds).unwrap_or(i64::MAX)
}

fn self_cache_path() -> Result<std::path::PathBuf> {
    Ok(state::config_directory()?.join("svm-self.json"))
}

fn load_self_cache() -> Option<SelfCache> {
    let path = self_cache_path().ok()?;
    let text = std::fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

fn fresh_self_cache() -> Option<SelfCache> {
    let cache = load_self_cache()?;
    (now_ms().saturating_sub(cache.checked_ms) < 3_600_000).then_some(cache)
}

fn save_self_cache(checked_ms: u64, record: &Value) -> Result<()> {
    let body = json!({ "checked_ms": checked_ms, "record": record });
    state::write_private_json(&self_cache_path()?, &body)
}

fn one_line_reason(reason: &str) -> String {
    let words = reason.split_whitespace().collect::<Vec<_>>().join(" ");
    if words.is_empty() {
        "unreachable".into()
    } else {
        words
    }
}

fn print_detail(record: &Value, checked: &str, inside: bool, name_supplied: bool) -> Result<()> {
    let id = text(record, "id");
    let name_reference = record
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .or_else(|| record.get("id").and_then(Value::as_str))
        .unwrap_or("self");
    let empty = Value::Null;
    let inbox = record.get("inbox").unwrap_or(&empty);
    let enabled = inbox.get("enabled").and_then(Value::as_bool) == Some(true);
    let email = if enabled {
        let new = inbox
            .get("new")
            .and_then(Value::as_u64)
            .map_or_else(|| "-".into(), |count| count.to_string());
        format!(
            "{} (on, senders: {}, {new} new)",
            text(inbox, "address"),
            crate::inbox::senders_text(inbox)
        )
    } else {
        let enable = if inside && !name_supplied {
            "si svm inbox enable".to_owned()
        } else {
            format!("si svm inbox enable {name_reference}")
        };
        format!("{} (off; turn it on: {enable})", text(inbox, "address"))
    };
    let memory = record
        .get("memory_mib")
        .and_then(Value::as_u64)
        .map_or_else(|| "-".into(), resources::memory_text);
    let disk = record
        .get("disk_mib")
        .and_then(Value::as_u64)
        .map_or_else(|| "-".into(), resources::memory_text);
    let vcpus = record
        .get("guest_vcpus")
        .and_then(Value::as_u64)
        .map_or_else(|| "-".into(), |count| format!("{count} vCPU"));
    let size = format!(
        "{memory} RAM, {vcpus}, {disk} disk, {}",
        text(record, "compute_mode")
    );
    let ports = detail_ports(record, name_reference);
    let permissions = detail_permissions(record);
    let sleep = policy_text(
        record
            .get("sleep")
            .ok_or("the API did not return a sleep policy; run si svm ls")?,
    )?;
    let toolsets = list_text(
        record
            .get("toolsets")
            .and_then(Value::as_array)
            .map(Vec::as_slice),
    );
    let connections = detail_connections(record);
    let labels = record
        .get("labels")
        .and_then(Value::as_object)
        .map(|labels| {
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
                .collect::<Vec<_>>()
                .join(", ")
        })
        .filter(|text| !text.is_empty())
        .unwrap_or_else(|| "none".into());
    let expires = match record.get("expires_at") {
        Some(Value::Number(number)) => number.as_i64().map_or_else(|| "-".into(), rfc3339_ms),
        _ => "never".into(),
    };
    let lines: [(&str, Vec<String>); 18] = [
        ("name", vec![text(record, "name")]),
        ("id", vec![id]),
        ("state", vec![text(record, "state")]),
        ("host", vec![text(record, "host")]),
        ("url", vec![text(record, "url")]),
        ("project", vec![text(record, "project")]),
        ("region", vec![text(record, "region")]),
        ("size", vec![size]),
        ("email", vec![email]),
        (
            "telegram",
            vec![crate::inbox::telegram_text(inbox).to_owned()],
        ),
        ("ports", ports),
        ("permissions", permissions),
        ("sleep", vec![sleep]),
        ("toolsets", vec![toolsets]),
        ("connections", vec![connections]),
        ("labels", vec![labels]),
        ("expires", vec![expires]),
        ("checked", vec![checked.to_owned()]),
    ];
    for (label, values) in lines {
        match values.split_first() {
            Some((first, rest)) => {
                println!("{label:<13}{first}");
                for value in rest {
                    println!("{}{value}", " ".repeat(13));
                }
            }
            None => println!("{label:<13}none"),
        }
    }
    Ok(())
}

struct DetailPort {
    port: String,
    access: String,
    address: String,
    link: String,
}

fn detail_ports(record: &Value, svm: &str) -> Vec<String> {
    let Some(ports) = record.get("ports").and_then(Value::as_array) else {
        return vec!["none".into()];
    };
    if ports.is_empty() {
        return vec!["none".into()];
    }
    let rows = ports
        .iter()
        .map(|port| {
            let number = port
                .get("port")
                .and_then(Value::as_u64)
                .map_or_else(|| "-".into(), |port| port.to_string());
            let access = text(port, "access");
            let link = if access == "authenticated" {
                format!(" (link: si svm port url {svm} {number})")
            } else {
                String::new()
            };
            DetailPort {
                port: number,
                access,
                address: text(port, "address"),
                link,
            }
        })
        .collect::<Vec<_>>();
    let port_width = rows
        .iter()
        .map(|row| row.port.chars().count())
        .max()
        .unwrap_or(0);
    let access_width = rows
        .iter()
        .map(|row| row.access.chars().count())
        .max()
        .unwrap_or(0);
    let address_width = rows
        .iter()
        .map(|row| row.address.chars().count())
        .max()
        .unwrap_or(0);
    rows.iter()
        .map(|row| {
            let line = format!(
                "{}{}  {}{}  {}{}{}",
                row.port,
                " ".repeat(port_width.saturating_sub(row.port.chars().count())),
                row.access,
                " ".repeat(access_width.saturating_sub(row.access.chars().count())),
                row.address,
                " ".repeat(address_width.saturating_sub(row.address.chars().count())),
                row.link
            );
            line.trim_end().to_owned()
        })
        .collect()
}

fn detail_permissions(record: &Value) -> Vec<String> {
    let Some(rules) = record.get("permissions").and_then(Value::as_array) else {
        return vec!["none".into()];
    };
    if rules.is_empty() {
        return vec!["none".into()];
    }
    rules
        .iter()
        .map(|rule| {
            let permissions = list_text(
                rule.get("permissions")
                    .and_then(Value::as_array)
                    .map(Vec::as_slice),
            );
            let to = rule.get("to").and_then(Value::as_object).map_or_else(
                || "any SVM".to_owned(),
                |selector| {
                    if selector.is_empty() {
                        "any SVM".to_owned()
                    } else {
                        selector
                            .iter()
                            .map(|(key, value)| {
                                format!(
                                    "{key}={}",
                                    value
                                        .as_str()
                                        .map_or_else(|| value.to_string(), str::to_owned)
                                )
                            })
                            .collect::<Vec<_>>()
                            .join(", ")
                    }
                },
            );
            format!("{permissions} → {to}")
        })
        .collect()
}

fn list_text(values: Option<&[Value]>) -> String {
    let values = values.map_or_default(|items| {
        items
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", ")
    });
    if values.is_empty() {
        "none".into()
    } else {
        values
    }
}

fn detail_connections(record: &Value) -> String {
    let Some(items) = record.get("connections").and_then(Value::as_array) else {
        return "none".into();
    };
    if items.is_empty() {
        return "none".into();
    }
    items
        .iter()
        .map(|item| {
            let name = item
                .get("name")
                .and_then(Value::as_str)
                .filter(|name| !name.is_empty())
                .or_else(|| item.get("connection").and_then(Value::as_str))
                .unwrap_or("-");
            match item.get("status").and_then(Value::as_str) {
                Some(status) if !status.is_empty() => format!("{name} ({status})"),
                _ => name.to_owned(),
            }
        })
        .collect::<Vec<_>>()
        .join(", ")
}
