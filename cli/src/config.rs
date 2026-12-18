//! The config file: the API origin, the default SVM and the telemetry choice. Old fields are ignored and dropped on the next write.

use crate::{
    Result,
    state::{self, config_path},
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::io;

pub(super) use crate::state::config_directory;

#[derive(Serialize, Deserialize, Default)]
pub(super) struct Config {
    pub(super) api_url: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub(super) default_svm: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) telemetry: Option<bool>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub(super) telemetry_notice: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub(super) telemetry_id: String,
}

#[allow(clippy::trivially_copy_pass_by_ref)]
fn is_false(value: &bool) -> bool {
    !*value
}

pub(super) fn read_config() -> Result<Config> {
    let started = crate::timing::started();
    let result = read_config_at(&config_path()?);
    if let Some(started) = started {
        crate::timing::emit("config", None, started, serde_json::json!({}));
    }
    result
}

fn read_config_at(path: &std::path::Path) -> Result<Config> {
    let text = match std::fs::read_to_string(path) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Config::default()),
        Err(error) => return Err(error.into()),
    };
    let value: Value = serde_json::from_str(&text).map_err(|_| {
        format!(
            "config file {} is not valid JSON; run si login",
            path.display()
        )
    })?;
    let api_url = value
        .get("api_url")
        .and_then(Value::as_str)
        .ok_or_else(|| {
            format!(
                "config file {} has no api_url; run si login",
                path.display()
            )
        })?;
    Ok(Config {
        api_url: api_url.into(),
        default_svm: value
            .get("default_svm")
            .and_then(Value::as_str)
            .unwrap_or("")
            .into(),
        telemetry: value.get("telemetry").and_then(Value::as_bool),
        telemetry_notice: value
            .get("telemetry_notice")
            .and_then(Value::as_bool)
            .unwrap_or(false),
        telemetry_id: value
            .get("telemetry_id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .into(),
    })
}

pub(super) fn update_config<T>(change: impl FnOnce(&mut Config) -> Result<T>) -> Result<T> {
    state::update(&config_path()?, read_config_at, change)
}

/// Saves the API origin of a completed login.
pub(super) fn set_api_url(api_url: &str) -> Result<()> {
    update_config(|config| {
        api_url.clone_into(&mut config.api_url);
        Ok(())
    })
}

/// Saves the SVM that commands use when they name none.
pub(super) fn set_default_svm(svm: &str) -> Result<()> {
    update_config(|config| {
        config.default_svm = svm.into();
        Ok(())
    })
}

/// Forgets the saved default when `si svm rm` deletes that SVM.
pub(super) fn clear_default_svm(svm: &str) -> Result<()> {
    update_config(|config| {
        if config.default_svm == svm {
            config.default_svm.clear();
        }
        Ok(())
    })
}
