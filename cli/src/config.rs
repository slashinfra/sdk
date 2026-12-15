//! The config file: the API origin, the default SVM and the telemetry choice. The 0.2.x key is gone; a leftover `key` is ignored and
//! dropped on the next write.

use crate::{Result, environment::environment};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    io::{self, Write},
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
};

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

pub(super) fn config_directory() -> Result<PathBuf> {
    let environment = environment()?;
    if let Some(directory) = &environment.si_config_dir {
        return Ok(directory.clone());
    }
    Ok(environment
        .home
        .as_ref()
        .ok_or("HOME is not set")?
        .join(".config/si"))
}

pub(super) fn config_path() -> Result<PathBuf> {
    Ok(config_directory()?.join("config.json"))
}

pub(super) fn read_config() -> Result<Config> {
    let started = crate::timing::started();
    let result = read_config_file();
    if let Some(started) = started {
        crate::timing::emit("config", None, started, serde_json::json!({}));
    }
    result
}

fn read_config_file() -> Result<Config> {
    let path = config_path()?;
    let text = match std::fs::read_to_string(&path) {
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

pub(super) fn write_config(config: &Config) -> Result<()> {
    write_private_json(&config_path()?, config)
}

/// Writes a JSON file atomically in its directory with mode 0600 and its directory mode 0700: a temporary file replaces the old one only
/// once every byte is written.
pub(super) fn write_private_json<T: Serialize + ?Sized>(path: &Path, value: &T) -> Result<()> {
    let directory = path.parent().ok_or("config path has no directory")?;
    std::fs::create_dir_all(directory)?;
    std::fs::set_permissions(directory, std::fs::Permissions::from_mode(0o700))?;
    let mut temporary = tempfile::NamedTempFile::new_in(directory)?;
    temporary
        .as_file()
        .set_permissions(std::fs::Permissions::from_mode(0o600))?;
    serde_json::to_writer_pretty(&mut temporary, value)?;
    writeln!(temporary)?;
    temporary.persist(path)?;
    Ok(())
}

/// Saves the SVM that commands use when they name none.
pub(super) fn set_default_svm(svm: &str) -> Result<()> {
    let mut config = read_config()?;
    config.default_svm = svm.into();
    write_config(&config)
}

/// Forgets the saved default when `si rm` deletes that SVM.
pub(super) fn clear_default_svm(svm: &str) -> Result<()> {
    let mut config = read_config()?;
    if config.default_svm != svm {
        return Ok(());
    }
    config.default_svm.clear();
    write_config(&config)
}
