use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Schedule, delete_json},
    json::{field, table, text, timestamp, write_json},
    svm::svm_and_value,
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};

/// Runs one `si svm schedule` command and returns the process exit code.
pub(super) fn run(command: &Schedule, json_output: bool, project: Option<&str>) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        Schedule::Add {
            svm,
            name,
            cron,
            tz,
            timeout,
            inbox_subject,
            inbox_text,
            concurrency,
            command,
        } => add(
            &connection,
            svm.as_deref(),
            ScheduleFields {
                name,
                cron,
                timezone: tz.as_deref(),
                concurrency,
            },
            &action_of(
                *timeout,
                inbox_subject.as_deref(),
                inbox_text.as_deref(),
                command,
            )?,
            json_output,
        )?,
        Schedule::Ls { svm } => list(&connection, svm.as_deref(), json_output)?,
        Schedule::Get { svm, schedule } => {
            get(&connection, svm.as_ref(), schedule.as_ref(), json_output)?;
        }
        Schedule::Rm { svm, schedule } => {
            delete(&connection, svm.as_ref(), schedule.as_ref(), json_output)?;
        }
        Schedule::Run { svm, schedule } => {
            run_now(&connection, svm.as_ref(), schedule.as_ref(), json_output)?;
        }
        Schedule::Runs { svm, schedule } => {
            runs(&connection, svm.as_ref(), schedule.as_ref(), json_output)?;
        }
        Schedule::Enable { svm, schedule } => {
            set_enabled(
                &connection,
                svm.as_ref(),
                schedule.as_ref(),
                true,
                json_output,
            )?;
        }
        Schedule::Disable { svm, schedule } => {
            set_enabled(
                &connection,
                svm.as_ref(),
                schedule.as_ref(),
                false,
                json_output,
            )?;
        }
    }
    Ok(0)
}

/// The fields of a new schedule that `si svm schedule add` names.
#[derive(Clone, Copy)]
struct ScheduleFields<'a> {
    name: &'a str,
    cron: &'a str,
    timezone: Option<&'a str>,
    concurrency: &'a str,
}

/// `POST /svms/:ref/schedules`: a command after `--`, or an inbox message from the two flags.
fn add(
    connection: &Connection,
    svm: Option<&str>,
    fields: ScheduleFields<'_>,
    action: &Value,
    json_output: bool,
) -> Result<()> {
    let reference = connection.reference(svm)?;
    let mut body = json!({
        "name": fields.name,
        "cron": fields.cron,
        "action": action,
        "concurrency": fields.concurrency,
    });
    if let Some(timezone) = fields.timezone {
        field(&mut body, "timezone", json!(timezone));
    }
    let schedule: Value = auth::checked(
        connection.send_json(
            Method::POST,
            &connection.scoped(&list_path(&reference)),
            &body,
        )?,
        "run si svm schedule ls",
    )?
    .body_json()?;
    if json_output {
        write_json(&schedule)?;
    } else {
        println!("{}", text(&schedule, "name"));
        eprintln!(
            "next fire: {}",
            timestamp(schedule.get("next_at").and_then(Value::as_i64).unwrap_or(0))
        );
    }
    Ok(())
}

/// The action of one fire: `-- command`, or `--inbox-subject` with `--inbox-text`.
fn action_of(
    timeout: Option<u64>,
    subject: Option<&str>,
    text: Option<&str>,
    words: &[String],
) -> Result<Value> {
    match (words.is_empty(), subject, text) {
        (false, None, None) => {
            let mut action = json!({ "type": "command", "command": words.join(" ") });
            if let Some(timeout) = timeout {
                field(&mut action, "timeout_s", json!(timeout));
            }
            Ok(action)
        }
        (true, Some(subject), Some(text)) => {
            if timeout.is_some() {
                return Err(usage(
                    "--timeout belongs to a command after --, not to an inbox message; run si svm schedule add --help",
                ));
            }
            Ok(json!({ "type": "inbox", "subject": subject, "text": text }))
        }
        (false, _, _) => Err(usage(
            "give either a command after -- or --inbox-subject and --inbox-text, not both; run si svm schedule add --help",
        )),
        (true, _, _) => Err(usage(
            "give a command after --, or both --inbox-subject and --inbox-text; run si svm schedule add --help",
        )),
    }
}

/// `GET /svms/:ref/schedules`: every schedule, by name, with its next fire.
fn list(connection: &Connection, svm: Option<&str>, json_output: bool) -> Result<()> {
    let reference = connection.reference(svm)?;
    let rows: Value = auth::checked(
        connection.send(
            Method::GET,
            &connection.scoped(&list_path(&reference)),
            vec![],
        )?,
        "run si login",
    )?
    .body_json()?;
    if json_output {
        return write_json(&rows);
    }
    let rows = rows
        .as_array()
        .ok_or("the API did not return a schedule list")?;
    if rows.is_empty() {
        eprintln!("no schedules; run si svm schedule add");
        return Ok(());
    }
    table(
        &["id", "name", "cron", "next", "state"],
        rows.iter().map(schedule_row).collect(),
    )
}

/// `GET /svms/:ref/schedules/:id`: one schedule, with its next fire.
fn get(
    connection: &Connection,
    svm: Option<&String>,
    schedule: Option<&String>,
    json_output: bool,
) -> Result<()> {
    let (svm, schedule) = svm_and_value(
        svm.map(String::as_str),
        schedule.map(String::as_str),
        "give a schedule id",
        "run si svm schedule ls",
    )?;
    let reference = connection.reference(svm)?;
    let row: Value = auth::checked(
        connection.send(
            Method::GET,
            &connection.scoped(&schedule_path(&reference, schedule)),
            vec![],
        )?,
        "run si svm schedule ls",
    )?
    .body_json()?;
    if json_output {
        write_json(&row)?;
    } else {
        table(
            &["id", "name", "cron", "next", "state"],
            vec![schedule_row(&row)],
        )?;
    }
    Ok(())
}

fn schedule_row(row: &Value) -> Vec<String> {
    vec![
        text(row, "id"),
        text(row, "name"),
        text(row, "cron"),
        timestamp(row["next_at"].as_i64().unwrap_or(0)),
        enabled_text(row),
    ]
}

/// `DELETE /svms/:ref/schedules/:id`: the schedule and its run history.
fn delete(
    connection: &Connection,
    svm: Option<&String>,
    schedule: Option<&String>,
    json_output: bool,
) -> Result<()> {
    let (svm, schedule) = svm_and_value(
        svm.map(String::as_str),
        schedule.map(String::as_str),
        "give a schedule id",
        "run si svm schedule ls",
    )?;
    let reference = connection.reference(svm)?;
    auth::checked(
        connection.send(
            Method::DELETE,
            &connection.scoped(&schedule_path(&reference, schedule)),
            vec![],
        )?,
        "run si svm schedule ls",
    )?;
    if json_output {
        write_json(&delete_json(schedule, None))?;
    } else {
        eprintln!("deleted schedule {schedule}");
    }
    Ok(())
}

/// `POST /svms/:ref/schedules/:id/run`: queue one fire now; the next fire does not move.
fn run_now(
    connection: &Connection,
    svm: Option<&String>,
    schedule: Option<&String>,
    json_output: bool,
) -> Result<()> {
    let (svm, schedule) = svm_and_value(
        svm.map(String::as_str),
        schedule.map(String::as_str),
        "give a schedule id",
        "run si svm schedule ls",
    )?;
    let reference = connection.reference(svm)?;
    let body: Value = auth::checked(
        connection.send(
            Method::POST,
            &connection.scoped(&format!("{}/run", schedule_path(&reference, schedule))),
            vec![],
        )?,
        "run si svm schedule ls",
    )?
    .body_json()?;
    if json_output {
        write_json(&body)?;
    } else {
        println!("{}", text(&body, "run"));
    }
    Ok(())
}

/// `GET /svms/:ref/schedules/:id/runs`: the last 50 fires, newest first.
fn runs(
    connection: &Connection,
    svm: Option<&String>,
    schedule: Option<&String>,
    json_output: bool,
) -> Result<()> {
    let (svm, schedule) = svm_and_value(
        svm.map(String::as_str),
        schedule.map(String::as_str),
        "give a schedule id",
        "run si svm schedule ls",
    )?;
    let reference = connection.reference(svm)?;
    let rows: Value = auth::checked(
        connection.send(
            Method::GET,
            &connection.scoped(&format!("{}/runs", schedule_path(&reference, schedule))),
            vec![],
        )?,
        "run si svm schedule ls",
    )?
    .body_json()?;
    if json_output {
        return write_json(&rows);
    }
    let rows = rows.as_array().ok_or("the API did not return a run list")?;
    if rows.is_empty() {
        eprintln!("the schedule has no runs; run si svm schedule run");
        return Ok(());
    }
    table(
        &["due", "started", "status", "job", "detail"],
        rows.iter()
            .map(|row| {
                vec![
                    timestamp(row["due_ms"].as_i64().unwrap_or(0)),
                    row["started_ms"]
                        .as_i64()
                        .map_or_else(|| "-".into(), timestamp),
                    text(row, "status"),
                    row["job"]
                        .as_i64()
                        .map_or_else(|| "-".into(), |job| job.to_string()),
                    text(row, "detail"),
                ]
            })
            .collect(),
    )
}

/// `PATCH /svms/:ref/schedules/:id` with one `enabled` value.
fn set_enabled(
    connection: &Connection,
    svm: Option<&String>,
    schedule: Option<&String>,
    enabled: bool,
    json_output: bool,
) -> Result<()> {
    let (svm, schedule) = svm_and_value(
        svm.map(String::as_str),
        schedule.map(String::as_str),
        "give a schedule id",
        "run si svm schedule ls",
    )?;
    let reference = connection.reference(svm)?;
    let body: Value = auth::checked(
        connection.send_json(
            Method::PATCH,
            &connection.scoped(&schedule_path(&reference, schedule)),
            &json!({ "enabled": enabled }),
        )?,
        "run si svm schedule ls",
    )?
    .body_json()?;
    if json_output {
        write_json(&body)?;
    } else {
        println!(
            "{} {}",
            text(&body, "name"),
            if enabled { "enabled" } else { "disabled" }
        );
    }
    Ok(())
}

fn list_path(reference: &str) -> String {
    format!("/svms/{}/schedules", encode(reference))
}

fn schedule_path(reference: &str, schedule: &str) -> String {
    format!("{}/{}", list_path(reference), encode(schedule))
}

fn enabled_text(row: &Value) -> String {
    if row["enabled"].as_bool() == Some(true) {
        "on".into()
    } else {
        "off".into()
    }
}
