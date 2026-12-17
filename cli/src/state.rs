//! The three state files of `si` (`config.json`, `credentials.json` and `cache.json`): one lock per file, a read-change-write
//! helper with atomic rename, and the credential-keyed cache.

use crate::{Result, environment::environment};
use serde::{Deserialize, Deserializer, Serialize, Serializer, de};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    fs::OpenOptions,
    io::{self, Write},
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

pub(super) const REFRESH_MARGIN_SECONDS: i64 = 60;
const NAME_TTL_SECONDS: i64 = 24 * 60 * 60;

/// An absolute time in Unix seconds, written as an RFC 3339 UTC string. Reading also accepts an integer of seconds (or milliseconds).
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct Timestamp(pub(super) i64);

impl Timestamp {
    pub(super) fn after_seconds(seconds: u64) -> Self {
        let added = i64::try_from(seconds).unwrap_or(i64::MAX);
        Self(now_seconds().saturating_add(added))
    }

    pub(super) fn unix(&self) -> i64 {
        self.0
    }

    pub(super) fn passed(&self, now: i64) -> bool {
        now >= self.0
    }

    pub(super) fn remaining(&self, now: i64) -> u64 {
        u64::try_from(self.0.saturating_sub(now)).unwrap_or(0)
    }

    pub(super) fn rfc3339(&self) -> String {
        chrono::DateTime::from_timestamp(self.0, 0).map_or_else(
            || self.0.to_string(),
            |date| date.to_rfc3339_opts(chrono::SecondsFormat::Secs, true),
        )
    }
}

impl Serialize for Timestamp {
    fn serialize<S: Serializer>(&self, serializer: S) -> std::result::Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.rfc3339())
    }
}

impl<'de> Deserialize<'de> for Timestamp {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        let value = Value::deserialize(deserializer)?;
        match value {
            Value::String(text) => chrono::DateTime::parse_from_rfc3339(&text)
                .map(|date| Self(date.timestamp()))
                .map_err(|_| de::Error::custom(format!("invalid RFC 3339 time: {text}"))),
            Value::Number(number) => number
                .as_i64()
                .or_else(|| number.as_u64().and_then(|value| i64::try_from(value).ok()))
                .map(|seconds| {
                    if seconds.abs() > 10_000_000_000 {
                        Self(seconds / 1000)
                    } else {
                        Self(seconds)
                    }
                })
                .ok_or_else(|| de::Error::custom("invalid time number")),
            Value::Null | Value::Bool(_) | Value::Array(_) | Value::Object(_) => {
                Err(de::Error::custom("a time must be an RFC 3339 string"))
            }
        }
    }
}

/// Seconds since the Unix epoch.
pub(super) fn now_seconds() -> i64 {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |duration| duration.as_secs());
    i64::try_from(seconds).unwrap_or(i64::MAX)
}

/// The endpoints discovered through the API (RFC 9728) and the authorization server (RFC 8414).
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Discovery {
    pub(super) resource: String,
    #[serde(default)]
    pub(super) issuer: String,
    pub(super) token_endpoint: String,
    #[serde(default)]
    pub(super) revocation_endpoint: Option<String>,
    #[serde(default)]
    pub(super) device_authorization_endpoint: String,
}

/// One cached access token, expired 60 s before its `expires_at`.
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct CachedToken {
    pub(super) access_token: String,
    pub(super) expires_at: Timestamp,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) resource: Option<String>,
}

impl CachedToken {
    pub(super) fn valid(&self, now: i64) -> bool {
        self.expires_at.unix().saturating_sub(now) > REFRESH_MARGIN_SECONDS
    }

    pub(super) fn fresh(access_token: String, expires_in: u64) -> Self {
        Self {
            access_token,
            expires_at: Timestamp::after_seconds(expires_in),
            resource: None,
        }
    }

    pub(super) fn with_resource(mut self, resource: &str) -> Self {
        self.resource = Some(resource.to_owned());
        self
    }
}

#[derive(Clone, Serialize, Deserialize)]
pub(super) struct CachedName {
    pub(super) id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) host: Option<String>,
    pub(super) saved_at: Timestamp,
}

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Entry {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) discovery: Option<Discovery>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) api_token: Option<CachedToken>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) machines_token: Option<CachedToken>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub(super) svm_tokens: BTreeMap<String, CachedToken>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) host_template: Option<String>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub(super) names: BTreeMap<String, CachedName>,
}

impl Entry {
    fn is_empty(&self) -> bool {
        self.discovery.is_none()
            && self.api_token.is_none()
            && self.machines_token.is_none()
            && self.svm_tokens.is_empty()
            && self.host_template.is_none()
            && self.names.is_empty()
    }

    fn prune(&mut self, now: i64) {
        if self
            .api_token
            .as_ref()
            .is_some_and(|token| !token.valid(now))
        {
            self.api_token = None;
        }
        if self
            .machines_token
            .as_ref()
            .is_some_and(|token| !token.valid(now))
        {
            self.machines_token = None;
        }
        self.svm_tokens.retain(|_, token| token.valid(now));
        self.names
            .retain(|_, name| now.saturating_sub(name.saved_at.unix()) < NAME_TTL_SECONDS);
    }
}

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Cache {
    pub(super) entries: BTreeMap<String, Entry>,
}

impl Cache {
    fn prune(&mut self, now: i64) {
        for entry in self.entries.values_mut() {
            entry.prune(now);
        }
        self.entries.retain(|_, entry| !entry.is_empty());
    }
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

pub(super) fn credentials_path() -> Result<PathBuf> {
    Ok(config_directory()?.join("credentials.json"))
}

pub(super) fn cache_path() -> Result<PathBuf> {
    Ok(config_directory()?.join("cache.json"))
}

fn lock_path(path: &Path) -> PathBuf {
    path.with_extension("lock")
}

/// Locks the state file's own lock file. The lock is released when the returned file drops.
fn lock(path: &Path) -> Result<std::fs::File> {
    let directory = path.parent().ok_or("state path has no directory")?;
    std::fs::create_dir_all(directory)?;
    std::fs::set_permissions(directory, std::fs::Permissions::from_mode(0o700))?;
    let lock = OpenOptions::new()
        .create(true)
        .read(true)
        .write(true)
        .truncate(false)
        .mode(0o600)
        .open(lock_path(path))?;
    lock.lock()?;
    Ok(lock)
}

/// Locks the file, reads its state, applies `change` and atomically replaces the file. The closure must not make a network call.
pub(super) fn update<T, R>(
    path: &Path,
    read: impl FnOnce(&Path) -> Result<T>,
    change: impl FnOnce(&mut T) -> Result<R>,
) -> Result<R>
where
    T: Serialize,
{
    let _lock = lock(path)?;
    let mut state = read(path)?;
    let before = serde_json::to_value(&state)?;
    let value = change(&mut state)?;
    if serde_json::to_value(&state)? != before {
        write_private_json(path, &state)?;
    }
    Ok(value)
}

/// Locks the cross-process fetch of one machines token, separate from the state files.
pub(super) fn fetch_lock() -> Result<std::fs::File> {
    lock(&config_directory()?.join("fetch.lock"))
}

/// Removes a state file under its lock.
pub(super) fn delete(path: &Path) -> Result<()> {
    let _lock = lock(path)?;
    match std::fs::remove_file(path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

/// Writes a JSON file atomically in its directory with mode 0600 and its directory mode 0700.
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

fn read_cache(path: &Path) -> Result<Cache> {
    let text = match std::fs::read_to_string(path) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Cache::default()),
        Err(error) => return Err(error.into()),
    };
    Ok(serde_json::from_str(&text).unwrap_or_default())
}

/// Reads the cache without locking; a cache that does not parse is empty.
pub(super) fn load_cache() -> Result<Cache> {
    read_cache(&cache_path()?)
}

pub(super) fn entry_key(api_base: &str, credential: &str) -> String {
    format!("{api_base}|{credential}")
}

pub(super) fn read_entry(api_base: &str, credential: &str) -> Result<Option<Entry>> {
    let cache = load_cache()?;
    Ok(cache.entries.get(&entry_key(api_base, credential)).cloned())
}

pub(super) fn update_cache<T>(change: impl FnOnce(&mut Cache) -> Result<T>) -> Result<T> {
    let path = cache_path()?;
    let value = update(&path, read_cache, |cache| {
        let value = change(cache)?;
        cache.prune(now_seconds());
        Ok(value)
    })?;
    let legacy = config_directory()?.join("key-tokens.json");
    match std::fs::remove_file(legacy) {
        Ok(()) => (),
        Err(error) if error.kind() == io::ErrorKind::NotFound => (),
        Err(error) => return Err(error.into()),
    }
    Ok(value)
}

pub(super) fn update_entry<T>(
    api_base: &str,
    credential: &str,
    change: impl FnOnce(&mut Entry) -> Result<T>,
) -> Result<T> {
    let key = entry_key(api_base, credential);
    update_cache(|cache| {
        let entry = cache.entries.entry(key).or_default();
        change(entry)
    })
}

pub(super) fn any_host_template(api_base: &str) -> Result<Option<String>> {
    let prefix = format!("{api_base}|");
    let cache = load_cache()?;
    Ok(cache
        .entries
        .iter()
        .filter(|(key, _)| key.starts_with(&prefix))
        .find_map(|(_, entry)| entry.host_template.clone()))
}

pub(super) fn host_template(api_base: &str, credential: &str) -> Result<Option<String>> {
    Ok(read_entry(api_base, credential)?.and_then(|entry| entry.host_template))
}

pub(super) fn save_host_template(api_base: &str, credential: &str, template: &str) -> Result<()> {
    let entry = read_entry(api_base, credential)?;
    if entry
        .as_ref()
        .and_then(|entry| entry.host_template.as_deref())
        .is_some_and(|saved| saved == template)
    {
        return Ok(());
    }
    update_entry(api_base, credential, |entry| {
        entry.host_template = Some(template.to_owned());
        Ok(())
    })
}

fn name_key(project: Option<&str>, name: &str) -> String {
    format!("{}|{name}", project.unwrap_or(""))
}

/// The cached SVM of a name under the API origin, credential and project, or None before its first lookup or after 24 h.
pub(super) fn svm_name(
    api_base: &str,
    credential: &str,
    project: Option<&str>,
    name: &str,
) -> Result<Option<CachedName>> {
    let now = now_seconds();
    Ok(read_entry(api_base, credential)?
        .and_then(|entry| entry.names.get(&name_key(project, name)).cloned())
        .filter(|cached| now.saturating_sub(cached.saved_at.unix()) < NAME_TTL_SECONDS))
}

pub(super) fn save_svm_name(
    api_base: &str,
    credential: &str,
    project: Option<&str>,
    name: &str,
    id: &str,
    host: Option<&str>,
) -> Result<()> {
    update_entry(api_base, credential, |entry| {
        entry.names.insert(
            name_key(project, name),
            CachedName {
                id: id.to_owned(),
                host: host.map(str::to_owned),
                saved_at: Timestamp(now_seconds()),
            },
        );
        Ok(())
    })
}

pub(super) fn clear_svm_name(
    api_base: &str,
    credential: &str,
    project: Option<&str>,
    name: &str,
) -> Result<()> {
    update_entry(api_base, credential, |entry| {
        entry.names.remove(&name_key(project, name));
        Ok(())
    })
}
