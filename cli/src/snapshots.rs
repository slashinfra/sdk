use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Snapshot, confirm_delete, delete_json, reference_name},
    images::{self, Progress, WaitOutcome},
    json::{table, text, timestamp, write_json},
};
use reqwest::Method;
use serde_json::{Value, json};
use std::time::{Duration, Instant};

/// Runs one `si svm snapshot` command and returns the process exit code.
pub(super) fn run(command: &Snapshot, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Snapshot::Create {
            svm,
            name,
            image,
            dockerfile,
            context,
            target,
            build_arg,
            engine,
            archive,
            registry,
            wait,
            timeout,
        } => {
            let started = Instant::now();
            let progress = if *wait && !json_output {
                Progress::new()
            } else {
                Progress::disabled()
            };
            let snapshot = if image.is_some() || dockerfile.is_some() || archive.is_some() {
                let request = images::ImageRequest {
                    image: image.as_deref(),
                    dockerfile: dockerfile.as_deref(),
                    context: context.as_deref(),
                    target: target.as_deref(),
                    build_args: build_arg,
                    engine: engine.as_deref(),
                    registry: registry.as_deref(),
                    archive: archive.as_deref(),
                };
                let mut prepared = images::prepare_source(&connection, &request, &progress)?;
                let mut initial = images::create_source_snapshot(
                    &connection,
                    &mut prepared,
                    name.as_deref(),
                    &progress,
                )?;
                if *wait {
                    images::announce(&progress, prepared.announcement.as_ref(), &initial)?;
                    let outcome = loop {
                        let next = format!(
                            "si svm create --snapshot {}",
                            images::snapshot_name(&initial)
                        );
                        match images::wait_snapshot(
                            &connection,
                            initial,
                            Duration::from_secs(timeout.unwrap_or(300)),
                            &progress,
                            started,
                            Some(&next),
                            Some("si svm snapshot ls"),
                        ) {
                            Ok(outcome) => break outcome,
                            Err(error) => {
                                initial = images::fallback_snapshot(
                                    &connection,
                                    &mut prepared,
                                    name.as_deref(),
                                    error,
                                    &progress,
                                )?;
                            }
                        }
                    };
                    match outcome {
                        WaitOutcome::Ready(record) => record,
                        WaitOutcome::Interrupted => return Ok(130),
                    }
                } else {
                    initial
                }
            } else {
                let reference = connection.reference(svm.as_deref())?;
                let body = match name {
                    Some(name) => json!({ "name": name }),
                    None => json!({}),
                };
                let created: Value = connection
                    .checked_json(
                        Method::POST,
                        &connection.scoped(&format!("/svms/{}/snapshots", encode(&reference))),
                        &body,
                    )?
                    .body_json()?;
                if *wait {
                    let next = format!(
                        "si svm create --snapshot {}",
                        images::snapshot_name(&created)
                    );
                    match images::wait_snapshot(
                        &connection,
                        created,
                        Duration::from_secs(timeout.unwrap_or(300)),
                        &progress,
                        started,
                        Some(&next),
                        Some("si svm snapshot create <svm> --wait"),
                    )? {
                        WaitOutcome::Ready(record) => record,
                        WaitOutcome::Interrupted => return Ok(130),
                    }
                } else {
                    created
                }
            };
            if json_output {
                write_json(&snapshot)?;
            } else {
                println!("{}", images::snapshot_name(&snapshot));
            }
        }
        Snapshot::Ls => {
            let rows: Value = connection
                .checked(Method::GET, &connection.scoped("/snapshots"), vec![])?
                .body_json()?;
            if json_output {
                write_json(&rows)?;
            } else {
                let rows = rows
                    .as_array()
                    .ok_or("the API did not return a snapshot list")?;
                if rows.is_empty() {
                    eprintln!("no snapshots; run si svm snapshot create <svm>");
                } else {
                    table(
                        &[
                            "id", "name", "state", "stored", "created", "source", "image",
                            "used by",
                        ],
                        rows.iter()
                            .map(|row| {
                                vec![
                                    text(row, "id"),
                                    text(row, "name"),
                                    text(row, "state"),
                                    stored_size(row),
                                    timestamp(row["created_ms"].as_i64().unwrap_or(0)),
                                    text(row, "source"),
                                    image_column(row),
                                    joined(row, "used_by"),
                                ]
                            })
                            .collect(),
                    )?;
                }
            }
        }
        Snapshot::Rename { snapshot, name } => {
            let row: Value = connection
                .checked_json(
                    Method::PATCH,
                    &connection.scoped(&path(snapshot)),
                    &json!({ "name": name }),
                )?
                .body_json()?;
            if json_output {
                write_json(&row)?;
            } else {
                println!("renamed to {}", text(&row, "name"));
            }
        }
        Snapshot::Rm { snapshot, yes } => {
            if !confirm_delete(*yes, &format!("Delete snapshot {snapshot}? [y/N]"))? {
                return Ok(1);
            }
            let response =
                connection.send(Method::DELETE, &connection.scoped(&path(snapshot)), vec![])?;
            if response.status() == reqwest::StatusCode::CONFLICT {
                let body = response.text()?;
                return Err(match dependents(&body) {
                    Some(used_by) => format!(
                        "snapshot \"{snapshot}\" is in use by {used_by}; delete those SVMs first"
                    )
                    .into(),
                    None => auth::error_of(&body, "run si svm snapshot ls"),
                });
            }
            auth::checked(response, "run si svm snapshot ls")?;
            if json_output {
                write_json(&delete_json(snapshot, reference_name("", snapshot)))?;
            } else {
                eprintln!("deleted snapshot {snapshot}");
            }
        }
    }
    Ok(0)
}

fn image_column(row: &Value) -> String {
    match row.get("image") {
        Some(Value::Null) | None => String::new(),
        Some(image) => match image.get("ref").and_then(Value::as_str) {
            Some(reference) => reference.to_owned(),
            None => "archive".to_owned(),
        },
    }
}

fn path(snapshot: &str) -> String {
    format!("/snapshots/{}", encode(snapshot))
}

/// The `used_by` list of a 409 `in use` body, as a readable list.
fn dependents(body: &str) -> Option<String> {
    let value: Value = serde_json::from_str(body).ok()?;
    let used_by: Vec<&str> = value
        .get("used_by")?
        .as_array()?
        .iter()
        .filter_map(Value::as_str)
        .collect();
    if used_by.is_empty() {
        return None;
    }
    Some(used_by.join(", "))
}

/// A JSON array such as `used_by`, as a comma-separated list.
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

/// `stored_bytes` of a snapshot as a short size.
pub(super) fn stored_size(row: &Value) -> String {
    let bytes = row["stored_bytes"].as_u64().unwrap_or(0);
    let units = ["B", "KiB", "MiB", "GiB", "TiB"];
    #[expect(clippy::cast_precision_loss, reason = "a byte count reads as a size")]
    let mut size = bytes as f64;
    let mut unit = 0;
    while size >= 1024.0 && unit < units.len() - 1 {
        size /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} B")
    } else {
        format!("{size:.1} {}", units.get(unit).copied().unwrap_or("B"))
    }
}
