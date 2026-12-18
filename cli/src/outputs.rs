//! The output table generated from `outputs.toml`, and the schemas that its records use.

include!(concat!(env!("OUT_DIR"), "/outputs.rs"));

use serde_json::{Map, Value};
use std::sync::OnceLock;

pub(crate) fn entry(path: &str) -> Option<&'static OutputEntry> {
    OUTPUTS.iter().find(|entry| entry.path == path)
}

pub(crate) fn json_schema_name(json: &str) -> Option<(bool, &str)> {
    if json == "stream" {
        return None;
    }
    if let Some(inner) = json
        .strip_prefix('[')
        .and_then(|value| value.strip_suffix(']'))
    {
        return Some((true, inner));
    }
    Some((false, json))
}

fn api_spec() -> &'static Value {
    static SPEC: OnceLock<Value> = OnceLock::new();
    SPEC.get_or_init(|| {
        serde_json::from_str(include_str!(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../spec/api.openapi.json"
        )))
        .unwrap_or(Value::Null)
    })
}

fn api_schema(name: &str) -> Option<Value> {
    api_spec()
        .get("components")?
        .get("schemas")?
        .get(name)
        .cloned()
}

fn cli_schema_source(name: &str) -> Option<&'static str> {
    CLI_SCHEMA_SOURCES
        .iter()
        .find(|schema| schema.name == name)
        .map(|schema| schema.source)
}

fn cli_schema(name: &str) -> Option<Value> {
    let source = cli_schema_source(name)?;
    serde_json::from_str(source).ok()
}

fn schema_value(name: &str) -> Option<Value> {
    cli_schema(name).or_else(|| api_schema(name))
}

pub(crate) fn kebab_case(name: &str) -> String {
    let mut output = String::with_capacity(name.len() + 4);
    for (index, character) in name.chars().enumerate() {
        if character.is_ascii_uppercase() && index > 0 {
            output.push('-');
        }
        output.push(character.to_ascii_lowercase());
    }
    output
}

fn find_ref(value: &Value, name: &str) -> bool {
    match value {
        Value::Object(map) => {
            if map.get("$ref").and_then(Value::as_str)
                == Some(format!("#/components/schemas/{name}").as_str())
            {
                return true;
            }
            map.values().any(|value| find_ref(value, name))
        }
        Value::Array(items) => items.iter().any(|value| find_ref(value, name)),
        Value::Null | Value::Bool(_) | Value::Number(_) | Value::String(_) => false,
    }
}

fn describes_schema(schema: &Value, name: &str, depth: usize) -> bool {
    if depth > 6 {
        return false;
    }
    if find_ref(schema, name) {
        return true;
    }
    let Some(reference) = schema
        .get("$ref")
        .and_then(Value::as_str)
        .and_then(|reference| reference.strip_prefix("#/components/schemas/"))
    else {
        return false;
    };
    api_schema(reference).is_some_and(|target| describes_schema(&target, name, depth + 1))
}

fn response_description(name: &str) -> Option<String> {
    let paths = api_spec().get("paths")?.as_object()?;
    for operations in paths.values() {
        let Some(operations) = operations.as_object() else {
            continue;
        };
        for operation in operations.values() {
            let Some(responses) = operation.get("responses").and_then(Value::as_object) else {
                continue;
            };
            for response in responses.values() {
                let schema = response
                    .get("content")
                    .and_then(|content| content.get("application/json"))
                    .and_then(|body| body.get("schema"));
                if let Some(schema) = schema
                    && describes_schema(schema, name, 0)
                    && let Some(description) = response.get("description").and_then(Value::as_str)
                    && !description.is_empty()
                {
                    return Some(description.to_owned());
                }
            }
        }
    }
    None
}

pub(crate) fn description(name: &str) -> String {
    let schema = schema_value(name).unwrap_or(Value::Null);
    if let Some(description) = schema.get("description").and_then(Value::as_str)
        && !description.is_empty()
    {
        return description.to_owned();
    }
    if let Some(title) = schema.get("title").and_then(Value::as_str)
        && !title.is_empty()
    {
        return title.to_owned();
    }
    response_description(name).unwrap_or_else(|| name.to_owned())
}

fn resolve_ref(value: &Value) -> Value {
    let Some(name) = value
        .get("$ref")
        .and_then(Value::as_str)
        .and_then(|reference| reference.strip_prefix("#/components/schemas/"))
    else {
        return value.clone();
    };
    api_schema(name)
        .or_else(|| cli_schema(name))
        .unwrap_or_else(|| value.clone())
}

fn property_names_of(schema: &Value, depth: usize) -> Vec<String> {
    if depth > 8 {
        return Vec::new();
    }
    let schema = resolve_ref(schema);
    let mut names = Vec::new();
    if let Some(properties) = schema.get("properties").and_then(Value::as_object) {
        for name in properties.keys() {
            if !names.contains(name) {
                names.push(name.clone());
            }
        }
    }
    for key in ["oneOf", "anyOf"] {
        if let Some(branches) = schema.get(key).and_then(Value::as_array) {
            for branch in branches {
                for name in property_names_of(branch, depth + 1) {
                    if !names.contains(&name) {
                        names.push(name);
                    }
                }
            }
        }
    }
    if names.is_empty()
        && let Some(items) = schema.get("items")
    {
        names = property_names_of(items, depth + 1);
    }
    names
}

pub(crate) fn property_names(name: &str) -> Vec<String> {
    schema_value(name).map_or_default(|schema| property_names_of(&schema, 0))
}

fn inline_refs(value: &Value, stack: &mut Vec<String>) -> Value {
    match value {
        Value::Object(map) => {
            if let Some(name) = map
                .get("$ref")
                .and_then(Value::as_str)
                .and_then(|reference| reference.strip_prefix("#/components/schemas/"))
            {
                if stack.iter().any(|seen| seen == name) {
                    return Value::Object(map.clone());
                }
                if let Some(target) = api_schema(name).or_else(|| cli_schema(name)) {
                    stack.push(name.to_owned());
                    let inlined = inline_refs(&target, stack);
                    stack.pop();
                    if map.len() == 1 {
                        return inlined;
                    }
                    let mut extras = Map::new();
                    for (key, value) in map {
                        if key != "$ref" {
                            extras.insert(key.clone(), inline_refs(value, stack));
                        }
                    }
                    if let Value::Object(mut object) = inlined {
                        for (key, value) in extras {
                            object.insert(key, value);
                        }
                        return Value::Object(object);
                    }
                    return inlined;
                }
                return Value::Object(map.clone());
            }
            let mut object = Map::new();
            for (key, value) in map {
                object.insert(key.clone(), inline_refs(value, stack));
            }
            Value::Object(object)
        }
        Value::Array(items) => {
            Value::Array(items.iter().map(|item| inline_refs(item, stack)).collect())
        }
        Value::Null | Value::Bool(_) | Value::Number(_) | Value::String(_) => value.clone(),
    }
}

fn schema_names() -> Vec<String> {
    let mut names = vec!["Error".to_owned()];
    for entry in OUTPUTS {
        if let Some((_, name)) = json_schema_name(entry.json)
            && !names.iter().any(|known| known == name)
        {
            names.push(name.to_owned());
        }
    }
    names
}

pub(crate) fn schema_list() -> Vec<(String, String)> {
    let mut list: Vec<(String, String)> = schema_names()
        .into_iter()
        .map(|name| (kebab_case(&name), description(&name)))
        .collect();
    list.sort_by(|left, right| left.0.cmp(&right.0));
    list.dedup_by(|left, right| left.0 == right.0);
    list
}

pub(crate) fn schema_by_name(input: &str) -> Option<Value> {
    let name = schema_names()
        .into_iter()
        .find(|name| kebab_case(name) == input || name.eq_ignore_ascii_case(input))?;
    let schema = schema_value(&name)?;
    let mut stack = vec![name];
    Some(inline_refs(&schema, &mut stack))
}
