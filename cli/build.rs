#![allow(clippy::disallowed_methods, clippy::panic)]

use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::process::Command;
use toml::{Table, Value as TomlValue};

fn main() {
    println!("cargo:rerun-if-env-changed=SI_SOURCE_SHA");
    let source = std::env::var("SI_SOURCE_SHA").unwrap_or_else(|_| {
        Command::new("git")
            .args(["rev-parse", "HEAD"])
            .output()
            .ok()
            .filter(|output| output.status.success())
            .map_or_else(
                || "unknown".to_owned(),
                |output| String::from_utf8_lossy(&output.stdout).trim().to_owned(),
            )
    });
    println!("cargo:rustc-env=SI_SOURCE_SHA={source}");
    if let Ok(target) = std::env::var("TARGET") {
        println!("cargo:rustc-env=SI_TARGET={target}");
    }

    let manifest = std::env::var("CARGO_MANIFEST_DIR").unwrap_or_else(|_| ".".to_owned());
    let manifest = Path::new(&manifest);
    let outputs_path = manifest.join("outputs.toml");
    let spec_path = manifest.join("../spec/api.openapi.json");
    let schemas_dir = manifest.join("schemas");
    println!("cargo:rerun-if-changed={}", outputs_path.display());
    println!("cargo:rerun-if-changed={}", spec_path.display());
    println!("cargo:rerun-if-changed={}", schemas_dir.display());

    let outputs_text = fs::read_to_string(&outputs_path)
        .unwrap_or_else(|error| panic!("cannot read {}: {error}", outputs_path.display()));
    let entries: Table =
        toml::from_str(&outputs_text).unwrap_or_else(|error| panic!("outputs.toml: {error}"));

    let spec_text = fs::read_to_string(&spec_path)
        .unwrap_or_else(|error| panic!("cannot read {}: {error}", spec_path.display()));
    let spec: Value = serde_json::from_str(&spec_text)
        .unwrap_or_else(|error| panic!("{} is not JSON: {error}", spec_path.display()));
    let api_schemas: BTreeSet<String> = spec
        .get("components")
        .and_then(|value| value.get("schemas"))
        .and_then(Value::as_object)
        .map_or_default(|map| map.keys().cloned().collect());

    let mut cli_schemas = BTreeMap::new();
    let directory = fs::read_dir(&schemas_dir)
        .unwrap_or_else(|error| panic!("cannot read {}: {error}", schemas_dir.display()));
    for entry in directory {
        let entry = entry.unwrap_or_else(|error| panic!("cannot read schemas: {error}"));
        let path = entry.path();
        if path.extension().and_then(|value| value.to_str()) != Some("json") {
            continue;
        }
        let file_name = path
            .file_name()
            .and_then(|value| value.to_str())
            .unwrap_or_default()
            .to_owned();
        let name = path
            .file_stem()
            .and_then(|value| value.to_str())
            .unwrap_or_default()
            .to_owned();
        let text = fs::read_to_string(&path)
            .unwrap_or_else(|error| panic!("cannot read schemas/{file_name}: {error}"));
        let value: Value = serde_json::from_str(&text)
            .unwrap_or_else(|error| panic!("schemas/{file_name} is not JSON: {error}"));
        if value.get("title").and_then(Value::as_str).is_none()
            || value.get("description").and_then(Value::as_str).is_none()
        {
            panic!("schemas/{file_name} needs a title and a description");
        }
        cli_schemas.insert(name, file_name);
    }

    for (path, fields) in &entries {
        let Some(fields) = fields.as_table() else {
            panic!("outputs.toml: {path}: not a table");
        };
        let Some(text) = fields.get("text").and_then(TomlValue::as_str) else {
            panic!("outputs.toml: {path}: missing text");
        };
        match fields.get("json").and_then(TomlValue::as_str) {
            Some("stream") => {}
            Some(json) => {
                let schema = json
                    .strip_prefix('[')
                    .and_then(|value| value.strip_suffix(']'))
                    .unwrap_or(json);
                assert!(
                    api_schemas.contains(schema) || cli_schemas.contains_key(schema),
                    "outputs.toml: {path}: unknown schema {json}"
                );
            }
            None => panic!("outputs.toml: {path}: missing json"),
        }
        assert!(!text.is_empty(), "outputs.toml: {path}: empty text");
        assert!(
            fields
                .get("example")
                .and_then(TomlValue::as_str)
                .is_some_and(|example| example.contains(&format!("si {path}"))),
            "outputs.toml: {path}: missing an example that runs si {path}"
        );
    }

    let mut generated = String::new();
    generated.push_str("pub(crate) struct OutputEntry {\n");
    generated.push_str("    pub(crate) path: &'static str,\n");
    generated.push_str("    pub(crate) text: &'static str,\n");
    generated.push_str("    pub(crate) json: &'static str,\n");
    generated.push_str("    pub(crate) example: &'static str,\n");
    generated.push_str("}\n\n");
    generated.push_str("pub(crate) const OUTPUTS: &[OutputEntry] = &[\n");
    for (path, fields) in &entries {
        let text = fields
            .get("text")
            .and_then(TomlValue::as_str)
            .unwrap_or_default();
        let json = fields
            .get("json")
            .and_then(TomlValue::as_str)
            .unwrap_or_default();
        let example = fields
            .get("example")
            .and_then(TomlValue::as_str)
            .unwrap_or_default();
        let line = format!(
            "    OutputEntry {{ path: {path:?}, text: {text:?}, json: {json:?}, example: {example:?} }},\n"
        );
        generated.push_str(&line);
    }
    generated.push_str("];\n\n");
    generated.push_str("pub(crate) struct CliSchemaSource {\n");
    generated.push_str("    pub(crate) name: &'static str,\n");
    generated.push_str("    pub(crate) source: &'static str,\n");
    generated.push_str("}\n\n");
    generated.push_str("pub(crate) const CLI_SCHEMA_SOURCES: &[CliSchemaSource] = &[\n");
    for (name, file_name) in &cli_schemas {
        let line = format!(
            "    CliSchemaSource {{ name: {name:?}, source: include_str!(concat!(env!(\"CARGO_MANIFEST_DIR\"), \"/schemas/{file_name}\")) }},\n"
        );
        generated.push_str(&line);
    }
    generated.push_str("];\n");

    let out_dir =
        std::env::var("OUT_DIR").unwrap_or_else(|error| panic!("OUT_DIR is not set: {error}"));
    let output = Path::new(&out_dir).join("outputs.rs");
    fs::write(&output, generated)
        .unwrap_or_else(|error| panic!("cannot write {}: {error}", output.display()));
}
