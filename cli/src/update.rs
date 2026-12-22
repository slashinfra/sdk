use crate::{
    Result,
    client::user_agent,
    environment::environment,
    json::write_json,
    timing::{Client, Response},
};
use semver::Version;
use serde::Deserialize;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fmt::Write as _,
    fs,
    io::{IsTerminal, Read, Write},
    os::unix::fs::PermissionsExt,
    path::Path,
    sync::mpsc::{self, Receiver, RecvTimeoutError},
    thread,
    time::{Duration, Instant},
};

#[derive(Deserialize)]
struct Manifest {
    schema_version: u32,
    version: String,
    targets: BTreeMap<String, Artifact>,
}
#[derive(Deserialize)]
struct Artifact {
    path: String,
    size: u64,
    sha256: String,
}

struct Lock(std::path::PathBuf);
impl Drop for Lock {
    fn drop(&mut self) {
        if let Err(error) = fs::remove_dir(&self.0) {
            eprintln!("cannot remove update lock {}: {error}", self.0.display());
        }
    }
}

pub(super) fn run(as_json: bool, check: bool) -> Result<u8> {
    let before = Version::parse(env!("CARGO_PKG_VERSION"))?;
    if check {
        return check_update(as_json, &before);
    }
    let path = fs::canonicalize(std::env::current_exe()?)?;
    let directory = path.parent().ok_or("executable has no parent directory")?;
    if !path.is_file() {
        return Err("the executable is not a regular file; reinstall with curl -fsSL https://slashinfra.com/install | sh".into());
    }
    let lock_path = directory.join(".si-install.lock");
    fs::create_dir(&lock_path).map_err(|error| format!("cannot lock {}: {error}; if no install, update or uninstall is running, remove this empty lock directory; for a read-only install, reinstall with curl -fsSL https://slashinfra.com/install | sh", lock_path.display()))?;
    let _lock = Lock(lock_path);
    let origin = origin()?;
    let client = update_client()?;
    let progress = Progress::new(!as_json && std::io::stderr().is_terminal());
    progress.show("checking for a new version")?;
    let version = latest(&client, &origin)?;
    if version <= before {
        progress.show("")?;
        return result(as_json, &before, &before, &Ok(String::new()), &path);
    }
    let root = release_url(&origin, &version);
    progress.show(&format!("downloading si {version}"))?;
    let manifest: Manifest = serde_json::from_slice(&get(
        &client,
        &format!("{root}/manifest.json"),
        1024 * 1024,
        &mut |_| Ok(()),
    )?)?;
    let target = target()?;
    let artifact = manifest
        .targets
        .get(target)
        .ok_or("the release does not support this compiled target")?;
    if manifest.schema_version != 1
        || manifest.version != version.to_string()
        || artifact.path != format!("cli/v{version}/si-{target}")
        || artifact.size == 0
        || artifact.size > 256 * 1024 * 1024
        || artifact.sha256.len() != 64
        || !artifact
            .sha256
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
    {
        return Err("invalid release manifest".into());
    }
    let notes = Notes::start(&root);
    let tenths = artifact.size.div_ceil(100_000);
    let data = get(
        &client,
        &format!("{root}/si-{target}"),
        artifact.size,
        &mut |received| {
            progress.show(&format!(
                "downloading si {version}: {}% of {}.{} MB",
                received * 100 / artifact.size,
                tenths / 10,
                tenths % 10
            ))
        },
    )?;
    progress.show(&format!("verifying si {version}"))?;
    let mut digest = String::new();
    for byte in Sha256::digest(&data) {
        write!(&mut digest, "{byte:02x}")?;
    }
    if data.len() as u64 != artifact.size || digest != artifact.sha256 {
        return Err("release binary checksum or size mismatch".into());
    }
    let mut candidate = tempfile::Builder::new().prefix(".si-update-").tempfile_in(directory).map_err(|error| format!("cannot write the install directory: {error}; reinstall with curl -fsSL https://slashinfra.com/install | sh"))?;
    candidate.write_all(&data)?;
    candidate.as_file().sync_all()?;
    candidate
        .as_file()
        .set_permissions(fs::Permissions::from_mode(0o755))?;
    // Close the writable handle before executing on Linux (ETXTBSY).
    let candidate = candidate.into_temp_path();
    let output = std::process::Command::new(&candidate)
        .arg("--version")
        .output()?;
    if !output.status.success() || output.stdout != format!("{version}\n").as_bytes() {
        return Err("the candidate binary reported the wrong version".into());
    }
    let identity = std::process::Command::new(&candidate)
        .arg("--identity")
        .output()?;
    if !identity.status.success() || identity.stdout != b"slashinfra-cli-v1\n" {
        return Err("the candidate binary has an invalid CLI identity".into());
    }
    candidate.persist(&path).map_err(|error| format!("cannot replace the executable: {error}; reinstall with curl -fsSL https://slashinfra.com/install | sh"))?;
    let notes = notes.wait();
    progress.show("")?;
    result(as_json, &before, &version, &notes, &path)
}

const NOTES_BUDGET: Duration = Duration::from_secs(5);

struct Notes {
    started: Instant,
    receiver: Receiver<std::result::Result<String, String>>,
}

impl Notes {
    fn start(root: &str) -> Self {
        let started = Instant::now();
        let (sender, receiver) = mpsc::channel();
        let root = root.to_owned();
        if let Ok(handle) = thread::Builder::new()
            .name("release-notes".into())
            .spawn(move || {
                drop(sender.send(fetch_available_notes(&root)));
            })
        {
            drop(handle);
        }
        Self { started, receiver }
    }

    fn wait(self) -> std::result::Result<String, String> {
        let remaining = NOTES_BUDGET
            .checked_sub(self.started.elapsed())
            .unwrap_or(Duration::ZERO);
        match self.receiver.recv_timeout(remaining) {
            Ok(result) => result,
            Err(RecvTimeoutError::Timeout) => Err("timed out".to_owned()),
            Err(RecvTimeoutError::Disconnected) => Err("notes download failed".to_owned()),
        }
    }
}

fn http_client(timeout: Duration) -> Result<Client> {
    Client::build(
        reqwest::blocking::Client::builder()
            .timeout(timeout)
            .connect_timeout(Duration::from_secs(5))
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(user_agent()),
        false,
    )
}

fn update_client() -> Result<Client> {
    http_client(Duration::from_secs(30))
}

fn notes_client() -> Result<Client> {
    http_client(Duration::from_secs(5))
}

fn check_update(as_json: bool, before: &Version) -> Result<u8> {
    let origin = origin()?;
    let client = update_client()?;
    let progress = Progress::new(!as_json && std::io::stderr().is_terminal());
    progress.show("checking for a new version")?;
    let version = latest(&client, &origin)?;
    if version <= *before {
        progress.show("")?;
        if as_json {
            write_json(&json!({
                "version_before": before.to_string(),
                "version_after": before.to_string(),
                "available": false,
            }))?;
        } else {
            println!("si {before} is the latest release");
        }
        return Ok(0);
    }
    let root = release_url(&origin, &version);
    let notes = fetch_available_notes(&root);
    progress.show("")?;
    if as_json {
        let changes = match &notes {
            Ok(text) => text.as_str(),
            Err(_) => "",
        };
        write_json(&json!({
            "version_before": before.to_string(),
            "version_after": version.to_string(),
            "available": true,
            "changes": changes,
        }))?;
    } else {
        println!("si {version} is available (installed: {before}); si update installs it");
        print_notes(&notes);
    }
    if let Err(reason) = &notes {
        report_notes_unavailable(&version, reason);
    }
    Ok(0)
}

fn fetch_available_notes(root: &str) -> std::result::Result<String, String> {
    load_notes(root).map_err(|error| one_line(&error))
}

fn load_notes(root: &str) -> Result<String> {
    let client = notes_client()?;
    let changelog = String::from_utf8(get(
        &client,
        &format!("{root}/changelog.md"),
        u64::MAX,
        &mut |_| Ok(()),
    )?)?;
    Ok(changelog
        .split_once('\n')
        .map_or("", |(_, notes)| notes)
        .trim()
        .to_owned())
}

fn print_notes(notes: &std::result::Result<String, String>) {
    if let Ok(text) = notes
        && !text.is_empty()
    {
        println!("\n{text}");
    }
}

fn one_line(error: &impl std::fmt::Display) -> String {
    error
        .to_string()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

fn refresh_skills(version: &Version, as_json: bool) {
    match crate::skill::refresh_user_skills(&version.to_string()) {
        Ok(refreshed) => {
            if !as_json {
                for (name, path) in refreshed {
                    println!("refreshed skill {name} at {path}");
                }
            }
        }
        Err(error) => eprintln!(
            "warning: could not refresh installed skills: {}",
            one_line(&error)
        ),
    }
}

fn report_notes_unavailable(version: &Version, reason: &str) {
    eprintln!("release notes unavailable ({reason}): {RELEASES}/tag/cli-v{version}");
}

pub(super) fn origin() -> Result<String> {
    if cfg!(debug_assertions) {
        Ok(environment()?
            .si_test_download_origin
            .clone()
            .unwrap_or_else(|| RELEASES.into()))
    } else {
        Ok(RELEASES.into())
    }
}
fn target() -> Result<&'static str> {
    match env!("SI_TARGET") {
        "aarch64-apple-darwin" => Ok("darwin-arm64"),
        "x86_64-apple-darwin" => Ok("darwin-x64"),
        "aarch64-unknown-linux-gnu" | "aarch64-unknown-linux-musl" => Ok("linux-arm64"),
        "x86_64-unknown-linux-gnu" | "x86_64-unknown-linux-musl" => Ok("linux-x64"),
        _ => Err("this compiled target does not support updates".into()),
    }
}
pub(super) fn strict_version(value: &str) -> Result<Version> {
    let version = Version::parse(value)?;
    if !version.pre.is_empty() || !version.build.is_empty() || version.to_string() != value {
        return Err("the release version must be a strict major.minor.patch version".into());
    }
    Ok(version)
}
const RELEASES: &str = "https://github.com/slashinfra/sdk/releases";

fn release_url(origin: &str, version: &Version) -> String {
    format!("{origin}/download/cli-v{version}")
}

pub(super) fn latest(client: &Client, origin: &str) -> Result<Version> {
    let response = client.get(format!("{origin}/latest")).send()?;
    let location = redirect(&response)?;
    strict_version(
        location
            .strip_prefix(&format!("{origin}/tag/cli-v"))
            .ok_or("unexpected latest release")?,
    )
}

fn redirect(response: &Response) -> Result<&str> {
    if !response.status().is_redirection() {
        return Err(format!("expected a GitHub redirect, got {}", response.status()).into());
    }
    Ok(response
        .headers()
        .get(reqwest::header::LOCATION)
        .ok_or("missing release location")?
        .to_str()?)
}

fn asset_host(url: &reqwest::Url) -> bool {
    url.scheme() == "https"
        && url.port().is_none()
        && url.username().is_empty()
        && url.password().is_none()
        && matches!(
            url.host_str(),
            Some("objects.githubusercontent.com" | "release-assets.githubusercontent.com")
        )
}

pub(crate) struct Progress(bool);

impl Progress {
    pub(crate) fn new(enabled: bool) -> Self {
        Self(enabled)
    }

    pub(crate) fn show(&self, text: &str) -> Result<()> {
        if self.0 {
            let mut error = std::io::stderr().lock();
            write!(error, "\r\x1b[2K{text}")?;
            error.flush()?;
        }
        Ok(())
    }

    /// Ends the rewritten line and keeps it.
    pub(crate) fn keep(&self, text: &str) -> Result<()> {
        if self.0 {
            let mut error = std::io::stderr().lock();
            write!(error, "\r\x1b[2K{text}\n")?;
            error.flush()?;
        }
        Ok(())
    }
}

fn get(
    client: &Client,
    url: &str,
    limit: u64,
    progress: &mut dyn FnMut(u64) -> Result<()>,
) -> Result<Vec<u8>> {
    let mut response = client.get(url).send()?;
    if response.status().is_redirection() {
        let destination = reqwest::Url::parse(redirect(&response)?)?;
        if !asset_host(&destination) {
            return Err("unexpected asset redirect".into());
        }
        response = client
            .get(destination)
            .send()
            .map_err(reqwest::Error::without_url)?;
    }
    if !response.status().is_success() {
        return Err(format!("download failed: HTTP {} from {url}", response.status()).into());
    }
    if response.content_length().is_some_and(|size| size > limit) {
        return Err("download exceeds the size limit".into());
    }
    let mut bytes = Vec::new();
    let mut chunk = [0u8; 16 * 1024];
    loop {
        let read = response.read(&mut chunk)?;
        if read == 0 {
            break;
        }
        bytes.extend_from_slice(chunk.get(..read).unwrap_or_default());
        if bytes.len() as u64 > limit {
            break;
        }
        progress(bytes.len() as u64)?;
    }
    if bytes.len() as u64 > limit {
        return Err("download exceeds the size limit".into());
    }
    Ok(bytes)
}

fn result(
    as_json: bool,
    before: &Version,
    after: &Version,
    notes: &std::result::Result<String, String>,
    path: &Path,
) -> Result<u8> {
    let changed = before != after;
    if as_json {
        let body = if changed {
            let notes_text = match notes {
                Ok(text) => text.as_str(),
                Err(_) => "",
            };
            json!({
                "version_before": before.to_string(),
                "version_after": after.to_string(),
                "changed": true,
                "path": path,
                "changes": notes_text,
            })
        } else {
            json!({
                "version_before": before.to_string(),
                "version_after": after.to_string(),
                "changed": false,
                "path": path,
            })
        };
        write_json(&body)?;
        if changed {
            refresh_skills(after, as_json);
        }
    } else if changed {
        println!("updated {before} to {after} at {}", path.display());
        print_notes(notes);
        refresh_skills(after, as_json);
    } else {
        println!("unchanged: {before} at {}", path.display());
    }
    if changed && let Err(reason) = notes {
        report_notes_unavailable(after, reason);
    }
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn github_release_urls() {
        assert_eq!(
            release_url(RELEASES, &Version::new(1, 2, 3)),
            "https://github.com/slashinfra/sdk/releases/download/cli-v1.2.3"
        );
    }

    #[test]
    fn only_github_asset_redirects() -> Result<()> {
        for (url, allowed) in [
            ("https://objects.githubusercontent.com/file", true),
            (
                "https://release-assets.githubusercontent.com/file?sig=abc",
                true,
            ),
            ("http://objects.githubusercontent.com/file", false),
            (
                "https://objects.githubusercontent.com.example.org/file",
                false,
            ),
            (
                "https://objects.githubusercontent.com@evil.example/file",
                false,
            ),
            (
                "https://release-assets.githubusercontent.com:8080/file",
                false,
            ),
        ] {
            assert_eq!(asset_host(&reqwest::Url::parse(url)?), allowed, "{url}");
        }
        Ok(())
    }
}
