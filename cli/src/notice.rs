use crate::{Result, client::user_agent, config::config_directory, timing::Client, update};
use serde::Deserialize;
use serde_json::json;
use std::{
    io::{self, IsTerminal, Write},
    os::unix::fs::PermissionsExt,
    path::PathBuf,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const CACHE: &str = "latest.json";
const DAY: u64 = 24 * 60 * 60;

#[derive(Deserialize)]
struct Latest {
    checked_at: u64,
    version: String,
}

/// Whether the cached latest CLI version is missing or a day old; the caller starts the detached refresh after the command.
pub(super) fn needs_refresh() -> Result<bool> {
    Ok(!cached()?.is_some_and(|latest| fresh(&latest)))
}

/// Prints the one update line after a command, on a terminal and without JSON output in effect.
pub(super) fn finish(as_json: bool) -> Result<()> {
    if as_json || !io::stdout().is_terminal() || !io::stderr().is_terminal() {
        return Ok(());
    }
    let Some(latest) = cached()? else {
        return Ok(());
    };
    let newest = update::strict_version(&latest.version)?;
    let current = semver::Version::parse(env!("CARGO_PKG_VERSION"))?;
    if newest > current {
        eprintln!("si {newest} is available (you have {current}): run si update");
    }
    Ok(())
}

/// Fetches the latest CLI version and stores it for the notice; the job deadline bounds the request.
pub(super) fn refresh_latest(deadline: Instant) -> Result<()> {
    let remaining = deadline.saturating_duration_since(Instant::now());
    if remaining.is_zero() {
        return Ok(());
    }
    let client = Client::build(
        reqwest::blocking::Client::builder()
            .timeout(remaining)
            .connect_timeout(remaining.min(Duration::from_secs(5)))
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(user_agent()),
        false,
    )?;
    write(&update::latest(&client, &update::origin()?)?)
}

fn cached() -> Result<Option<Latest>> {
    let text = match std::fs::read_to_string(cache_path()?) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    // The cache is disposable: a partial or older file is a miss, and the next refresh replaces it.
    match serde_json::from_str(&text) {
        Ok(latest) => Ok(Some(latest)),
        Err(_) => Ok(None),
    }
}

fn fresh(latest: &Latest) -> bool {
    now().is_ok_and(|now| now.saturating_sub(latest.checked_at) <= DAY)
}

fn write(version: &semver::Version) -> Result<()> {
    let path = cache_path()?;
    let directory = path.parent().ok_or("latest cache path has no directory")?;
    std::fs::create_dir_all(directory)?;
    std::fs::set_permissions(directory, std::fs::Permissions::from_mode(0o700))?;
    let mut temporary = tempfile::NamedTempFile::new_in(directory)?;
    temporary
        .as_file()
        .set_permissions(std::fs::Permissions::from_mode(0o600))?;
    serde_json::to_writer_pretty(
        &mut temporary,
        &json!({"checked_at": now()?, "version": version.to_string()}),
    )?;
    writeln!(temporary)?;
    temporary.persist(path)?;
    Ok(())
}

fn cache_path() -> Result<PathBuf> {
    Ok(config_directory()?.join(CACHE))
}

fn now() -> Result<u64> {
    Ok(SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs())
}
