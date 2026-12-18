//! `serde_json::Value` helpers: the fields of an API answer, the fields of a request body, and the result on standard output.

use crate::{Result, environment::environment};
use serde_json::Value;
use std::io::{self, Write};

/// Adds a field to a JSON body; every body that the CLI builds is an object.
pub(super) fn field(body: &mut Value, name: &str, value: Value) {
    if let Some(object) = body.as_object_mut() {
        object.insert(name.to_owned(), value);
    }
}

pub(super) fn text(body: &Value, field: &str) -> String {
    body.get(field)
        .and_then(Value::as_str)
        .unwrap_or("-")
        .into()
}

/// A JSON integer as a RAM or CPU amount, with `format`; `-` when the API did not send it.
pub(super) fn amount(body: &Value, field: &str, format: fn(u64) -> String) -> String {
    body.get(field)
        .and_then(Value::as_u64)
        .map_or_else(|| "-".into(), format)
}

/// A JSON time in milliseconds, as `YYYY-MM-DD HH:MM:SSZ`; `-` when the field is absent.
pub(super) fn timestamp(milliseconds: i64) -> String {
    chrono::DateTime::from_timestamp_millis(milliseconds).map_or_else(
        || "-".into(),
        |date| date.format("%Y-%m-%d %H:%M:%SZ").to_string(),
    )
}

/// The current time in milliseconds since the Unix epoch.
pub(super) fn now_ms() -> u64 {
    if cfg!(debug_assertions)
        && let Ok(environment) = environment()
        && let Some(now) = environment.si_test_now_ms
    {
        return now;
    }
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |duration| {
            u64::try_from(duration.as_millis()).unwrap_or(u64::MAX)
        })
}

/// A time in milliseconds as RFC 3339 UTC with whole seconds; `-` when the value is absent.
pub(super) fn rfc3339_ms(milliseconds: i64) -> String {
    chrono::DateTime::from_timestamp_millis(milliseconds).map_or_else(
        || "-".into(),
        |date| date.to_rfc3339_opts(chrono::SecondsFormat::Secs, true),
    )
}

/// The age of a time in milliseconds: whole minutes below an hour (at least one), else whole hours.
pub(super) fn age(now_ms: u64, then_ms: u64) -> String {
    let age = now_ms.saturating_sub(then_ms);
    if age < 3_600_000 {
        format!("{} min", (age / 60_000).max(1))
    } else {
        format!("{} h", age / 3_600_000)
    }
}

/// A header and rows as aligned columns, two spaces apart.
pub(super) fn table(header: &[&str], rows: Vec<Vec<String>>) -> Result<()> {
    let rows: Vec<Vec<String>> =
        std::iter::once(header.iter().map(|cell| (*cell).into()).collect())
            .chain(rows)
            .collect();
    let widths: Vec<usize> = (0..header.len())
        .map(|column| {
            rows.iter()
                .filter_map(|row| row.get(column))
                .map(|cell| cell.chars().count())
                .max()
                .unwrap_or(0)
        })
        .collect();
    let mut output = io::stdout().lock();
    for row in rows {
        let line = row
            .iter()
            .zip(&widths)
            .map(|(cell, width)| {
                format!(
                    "{cell}{}",
                    " ".repeat(width.saturating_sub(cell.chars().count()))
                )
            })
            .collect::<Vec<_>>()
            .join("  ");
        writeln!(output, "{}", line.trim_end())?;
    }
    Ok(())
}

/// The one JSON line of `--json`.
pub(super) fn write_json(value: &Value) -> Result<()> {
    writeln!(io::stdout().lock(), "{value}")?;
    Ok(())
}
