//! `si org usage`: the usage totals of a project.

use crate::{
    Result, auth,
    client::Connection,
    json::{rfc3339_ms, write_json},
    usage,
};
use reqwest::Method;
use serde::de::{MapAccess, Visitor};
use serde::{Deserialize, Deserializer};
use serde_json::Value;
use std::fmt;

pub(super) fn run(
    from: Option<&str>,
    to: Option<&str>,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::api(project)?;
    let from = from.map(|value| parse_time(value, "--from")).transpose()?;
    let to = to.map(|value| parse_time(value, "--to")).transpose()?;
    let mut query = url::form_urlencoded::Serializer::new(String::new());
    if let Some(from) = from {
        query.append_pair("from", &from.to_string());
    }
    if let Some(to) = to {
        query.append_pair("to", &to.to_string());
    }
    let query = query.finish();
    let path = if query.is_empty() {
        "/usage".to_owned()
    } else {
        format!("/usage?{query}")
    };
    let response = auth::checked(
        connection.send(Method::GET, &connection.scoped(&path), vec![])?,
        "run si login",
    )?;
    let text = response.text()?;
    let record: Value = serde_json::from_str(&text)?;
    if json_output {
        write_json(&record)?;
        return Ok(0);
    }
    let ordered: OrderedUsage = serde_json::from_str(&text)?;
    let from_ms = record.get("from_ms").and_then(Value::as_i64).unwrap_or(0);
    let to_ms = record.get("to_ms").and_then(Value::as_i64).unwrap_or(0);
    let width = ordered
        .totals
        .0
        .iter()
        .map(|(metric, _)| metric.chars().count())
        .chain(std::iter::once("period".len()))
        .max()
        .unwrap_or(0);
    println!(
        "{:<width$}  {} to {}",
        "period",
        rfc3339_ms(from_ms),
        rfc3339_ms(to_ms)
    );
    for (metric, value) in ordered.totals.0 {
        let number = value.as_i64().map_or_else(
            || {
                value
                    .as_u64()
                    .map_or_else(|| "-".into(), |number| number.to_string())
            },
            |number| number.to_string(),
        );
        println!("{metric:<width$}  {number}");
    }
    Ok(0)
}

fn parse_time(value: &str, flag: &str) -> Result<i64> {
    if let Ok(time) = chrono::DateTime::parse_from_rfc3339(value) {
        return Ok(time.timestamp_millis());
    }
    if let Ok(date) = chrono::NaiveDate::parse_from_str(value, "%Y-%m-%d")
        && let Some(midnight) = date.and_hms_opt(0, 0, 0)
    {
        return Ok(midnight.and_utc().timestamp_millis());
    }
    Err(usage(format!(
        "{flag} takes an RFC 3339 time or a date such as 2026-12-01"
    )))
}

#[derive(Deserialize)]
struct OrderedUsage {
    totals: OrderedMap,
}

struct OrderedMap(Vec<(String, Value)>);

impl<'de> Deserialize<'de> for OrderedMap {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        deserializer.deserialize_map(OrderedMapVisitor)
    }
}

struct OrderedMapVisitor;

impl<'de> Visitor<'de> for OrderedMapVisitor {
    type Value = OrderedMap;

    fn expecting(&self, formatter: &mut fmt::Formatter) -> fmt::Result {
        formatter.write_str("an object")
    }

    fn visit_map<A: MapAccess<'de>>(
        self,
        mut access: A,
    ) -> std::result::Result<Self::Value, A::Error> {
        let mut fields = Vec::new();
        while let Some(key) = access.next_key::<String>()? {
            let value = access.next_value::<Value>()?;
            fields.push((key, value));
        }
        Ok(OrderedMap(fields))
    }
}
