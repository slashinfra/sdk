use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::Connection,
    json::{table, text, timestamp, write_json},
    ports::duration_seconds,
};
use reqwest::Method;
use serde_json::Value;

/// Runs `si org audit` and returns the process exit code.
pub(super) fn run(
    action: Option<&str>,
    actor: Option<&str>,
    from: Option<&str>,
    to: Option<&str>,
    json_output: bool,
) -> Result<u8> {
    let connection = Connection::api(None)?;
    let from = from
        .map(|value| time_milliseconds(value, "--from"))
        .transpose()?;
    let to = to
        .map(|value| time_milliseconds(value, "--to"))
        .transpose()?;
    let mut entries = Vec::new();
    let mut cursor: Option<String> = None;
    loop {
        let mut query = url::form_urlencoded::Serializer::new(String::new());
        if let Some(action) = action {
            query.append_pair("action", action);
        }
        if let Some(actor) = actor {
            query.append_pair("actor", actor);
        }
        if let Some(from) = from {
            query.append_pair("from", &from.to_string());
        }
        if let Some(to) = to {
            query.append_pair("to", &to.to_string());
        }
        if let Some(cursor) = &cursor {
            query.append_pair("cursor", cursor);
        }
        let page: Value = auth::checked(
            connection.send(Method::GET, &format!("/audit?{}", query.finish()), vec![])?,
            "run si login",
        )?
        .body_json()?;
        let rows = page
            .get("entries")
            .and_then(Value::as_array)
            .ok_or("the API did not return an audit log")?;
        entries.extend(rows.iter().cloned());
        match page.get("next_cursor").and_then(Value::as_str) {
            Some(next) => cursor = Some(next.into()),
            None => break,
        }
    }
    if json_output {
        write_json(&Value::Array(entries))?;
        return Ok(0);
    }
    if entries.is_empty() {
        eprintln!("no audit rows");
    } else {
        table(
            &["at", "actor", "action", "target", "ip"],
            entries
                .iter()
                .map(|row| {
                    vec![
                        timestamp(row["at_ms"].as_i64().unwrap_or(0)),
                        text(row, "actor"),
                        text(row, "action"),
                        text(row, "target"),
                        text(row, "ip"),
                    ]
                })
                .collect(),
        )?;
    }
    Ok(0)
}

/// The absolute timestamp in milliseconds that a duration such as `1h` names, counting back from now.
pub(super) fn time_milliseconds(value: &str, flag: &str) -> Result<i64> {
    let seconds = match value.trim() {
        "0" | "0s" => 0,
        _ => duration_seconds(value, flag)?,
    };
    let milliseconds = i64::try_from(seconds)
        .unwrap_or(i64::MAX)
        .saturating_mul(1000);
    Ok(chrono::Utc::now()
        .timestamp_millis()
        .saturating_sub(milliseconds))
}
