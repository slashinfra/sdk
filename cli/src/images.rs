//! Image snapshot helpers: uploads, digest progress and waiting for `POST /snapshots`.

use crate::{
    Failure, Result,
    auth::{self, JsonBody},
    client::{Connection, encode},
    json::{field, text},
};
use reqwest::{Method, blocking::Body};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    ffi::OsStr,
    fmt::Write as _,
    io::{self, IsTerminal, Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, ExitStatus, Stdio},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    time::{Duration, Instant},
};
use tempfile::NamedTempFile;

/// The largest archive the API accepts in one upload: 5 GiB.
pub(super) const MAX_ARCHIVE_BYTES: u64 = 5 * 1024 * 1024 * 1024;
/// The shortcut waits up to 30 minutes for a snapshot.
pub(super) const SHORTCUT_WAIT: Duration = Duration::from_mins(30);
const POLL_INTERVAL: Duration = Duration::from_secs(1);
const PROBE_TIMEOUT: Duration = Duration::from_secs(3);
const NO_ENGINE_MESSAGE: &str = "Building a Dockerfile needs a container engine on this computer";
const NO_ENGINE_FIX: &str =
    "Install Docker, Podman or OrbStack; or build and push the image elsewhere and use --image.";
const BUILD_FAILED_FIX: &str = "Fix the Dockerfile; the build output is above.";
const IMAGE_PLATFORM_MESSAGE: &str = "This image has no linux/amd64 variant.";
const IMAGE_PLATFORM_FIX: &str = "Build it with --platform linux/amd64: si does this for --dockerfile; for your own builds add the flag.";
const ARM64_MAC_WARNING: &str =
    "warning: building linux/amd64 on an arm64 Mac runs under emulation and is slower.";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Engine {
    Docker,
    Podman,
    Nerdctl,
    Container,
    Buildah,
}

impl Engine {
    const ALL: [Self; 5] = [
        Self::Docker,
        Self::Podman,
        Self::Nerdctl,
        Self::Container,
        Self::Buildah,
    ];

    fn from_name(name: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|engine| engine.name() == name)
    }

    fn name(self) -> &'static str {
        match self {
            Self::Docker => "docker",
            Self::Podman => "podman",
            Self::Nerdctl => "nerdctl",
            Self::Container => "container",
            Self::Buildah => "buildah",
        }
    }

    fn probe_args(self) -> &'static [&'static str] {
        match self {
            Self::Docker => &["version", "--format", "{{.Server.Version}}"],
            Self::Podman | Self::Nerdctl => &["info"],
            Self::Container => &["system", "status"],
            Self::Buildah => &["version"],
        }
    }

    fn start_command(self) -> &'static str {
        match self {
            Self::Docker => {
                "Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start."
            }
            Self::Podman => "podman machine start",
            Self::Nerdctl => "Start Rancher Desktop, or run limactl start.",
            Self::Container => "container system start",
            Self::Buildah => "Check buildah version.",
        }
    }

    fn remove_args(self, tag: &str) -> Vec<String> {
        match self {
            Self::Container => vec!["image".into(), "delete".into(), tag.into()],
            Self::Docker | Self::Podman | Self::Nerdctl | Self::Buildah => {
                vec!["rmi".into(), tag.into()]
            }
        }
    }
}

struct Detection {
    running: Option<Engine>,
    stopped: Vec<Engine>,
    explicit: bool,
}

pub(super) struct ImageRequest<'a> {
    pub(super) image: Option<&'a str>,
    pub(super) dockerfile: Option<&'a str>,
    pub(super) context: Option<&'a str>,
    pub(super) target: Option<&'a str>,
    pub(super) build_args: &'a [String],
    pub(super) engine: Option<&'a str>,
    pub(super) registry: Option<&'a str>,
    pub(super) archive: Option<&'a str>,
}

pub(super) enum Announcement {
    Registry { image: String },
}

pub(super) struct LocalImage {
    engine: Engine,
    reference: String,
}

pub(super) struct PreparedSource {
    pub(super) source: Value,
    pub(super) announcement: Option<Announcement>,
    pub(super) fallback: Option<LocalImage>,
}

enum LocalImageLookup {
    Absent,
    LocalOnly,
    RegistryDigest(String),
}

#[derive(Clone)]
pub(super) struct Progress {
    enabled: bool,
    state: Arc<Mutex<ProgressState>>,
}

struct ProgressState {
    terminal: bool,
    live: bool,
    last: Option<String>,
}

impl Progress {
    pub(super) fn new() -> Self {
        Self::with_enabled(true)
    }

    pub(super) fn disabled() -> Self {
        Self::with_enabled(false)
    }

    fn with_enabled(enabled: bool) -> Self {
        Self {
            enabled,
            state: Arc::new(Mutex::new(ProgressState {
                terminal: io::stderr().is_terminal(),
                live: false,
                last: None,
            })),
        }
    }

    /// A permanent line on standard error.
    pub(super) fn line(&self, value: &str) -> io::Result<()> {
        if !self.enabled {
            return Ok(());
        }
        self.end_line()?;
        let mut error = io::stderr().lock();
        writeln!(error, "{value}")?;
        error.flush()
    }

    /// A progress line: rewritten in place at a terminal, plain lines otherwise.
    pub(super) fn update(&self, value: &str) -> io::Result<()> {
        if !self.enabled {
            return Ok(());
        }
        let mut state = self
            .state
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if state.last.as_deref() == Some(value) {
            return Ok(());
        }
        let mut error = io::stderr().lock();
        if state.terminal {
            write!(error, "\r\x1b[2K{value}")?;
            state.live = true;
        } else {
            writeln!(error, "{value}")?;
        }
        error.flush()?;
        state.last = Some(value.to_owned());
        Ok(())
    }

    pub(super) fn end_line(&self) -> io::Result<()> {
        let mut state = self
            .state
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if state.terminal && state.live {
            let mut error = io::stderr().lock();
            writeln!(error)?;
            error.flush()?;
            state.live = false;
        }
        state.last = None;
        Ok(())
    }
}

pub(super) fn bytes_text(bytes: u64) -> String {
    #[expect(clippy::cast_precision_loss, reason = "a byte count reads as a size")]
    let size = bytes as f64;
    if bytes >= 1_000_000_000 {
        format!("{:.1} GB", size / 1_000_000_000.0)
    } else if bytes >= 1_000_000 {
        format!("{:.0} MB", size / 1_000_000.0)
    } else if bytes >= 1_000 {
        format!("{:.0} KB", size / 1_000.0)
    } else {
        format!("{bytes} B")
    }
}

pub(super) fn short_digest(digest: &str) -> String {
    if let Some(hex) = digest.strip_prefix("sha256:") {
        let short: String = hex.chars().take(12).collect();
        return format!("sha256:{short}");
    }
    digest.chars().take(19).collect()
}

pub(super) fn duration_text(duration: Duration) -> String {
    let millis = duration.as_millis();
    if millis < 60_000 {
        format!("{:.1} s", duration.as_secs_f64())
    } else {
        let seconds = duration.as_secs();
        format!("{} m {} s", seconds / 60, seconds % 60)
    }
}

pub(super) fn snapshot_name(record: &Value) -> String {
    record
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .or_else(|| record.get("id").and_then(Value::as_str))
        .unwrap_or("snapshot")
        .to_owned()
}

/// A registry source for `POST /snapshots`; `--registry` names a connection id or host.
pub(super) fn registry_source(
    connection: &Connection,
    image: &str,
    registry: Option<&str>,
) -> Result<Value> {
    let mut source = json!({ "kind": "registry", "ref": image });
    if let Some(reference) = registry {
        let rows: Value = auth::checked(
            connection.send(Method::GET, "/connections", vec![])?,
            "run si org connection ls",
        )?
        .body_json()?;
        let matched = rows
            .as_array()
            .ok_or("the API did not return a connection list")?
            .iter()
            .find(|row| {
                text(row, "provider") == "registry"
                    && (text(row, "id") == reference || text(row, "account") == reference)
            });
        let id = matched.map_or_else(|| reference.to_owned(), |row| text(row, "id"));
        field(&mut source, "connection", json!(id));
    }
    Ok(source)
}

/// An archive source for `POST /snapshots`, uploading the tar to its presigned PUT.
pub(super) fn archive_source(
    connection: &Connection,
    archive: &str,
    progress: &Progress,
) -> Result<Value> {
    let upload = upload_archive(connection, archive, progress)?;
    Ok(json!({ "kind": "archive", "upload": upload }))
}

pub(super) fn create_snapshot(
    connection: &Connection,
    source: &Value,
    name: Option<&str>,
) -> Result<Value> {
    let mut body = json!({ "source": source });
    if let Some(name) = name {
        field(&mut body, "name", json!(name));
    }
    connection
        .checked_json(Method::POST, &connection.scoped("/snapshots"), &body)?
        .body_json()
}

pub(super) fn announce_registry(progress: &Progress, image: &str, record: &Value) -> Result<()> {
    let info = record.get("image");
    let digest = info
        .and_then(|image| image.get("digest"))
        .and_then(Value::as_str)
        .unwrap_or("");
    if digest.is_empty() {
        return Ok(());
    }
    let short = short_digest(digest);
    let line = if record
        .get("reused")
        .and_then(Value::as_bool)
        .unwrap_or(false)
    {
        format!(
            "{image} → {short}  reused snapshot {}",
            snapshot_name(record)
        )
    } else {
        let platform = info
            .and_then(|image| image.get("platform"))
            .and_then(Value::as_str)
            .unwrap_or("linux/amd64");
        format!("{image} → {short}  {platform}")
    };
    progress.line(&line)?;
    Ok(())
}

pub(super) fn prepare_source(
    connection: &Connection,
    request: &ImageRequest<'_>,
    progress: &Progress,
) -> Result<PreparedSource> {
    let path_env = crate::environment::environment()?.path.clone();
    if let Some(dockerfile) = request.dockerfile {
        let engine = dockerfile_engine(request.engine, path_env.as_deref(), PROBE_TIMEOUT)?;
        if let Some(warning) =
            build_emulation_warning(cfg!(all(target_os = "macos", target_arch = "aarch64")))
        {
            eprintln!("{warning}");
        }
        let source = build_dockerfile(
            connection,
            engine,
            dockerfile,
            request.context,
            request.target,
            request.build_args,
            progress,
        )?;
        return Ok(PreparedSource {
            source,
            announcement: None,
            fallback: None,
        });
    }
    if let Some(image) = request.image {
        if let Some(engine) = image_engine(request.engine, path_env.as_deref(), PROBE_TIMEOUT)? {
            match inspect_local_image(engine, image)? {
                LocalImageLookup::RegistryDigest(same_as) => {
                    let source = registry_source(connection, &same_as, request.registry)?;
                    progress.line(&format!("{image} → local image, same as {same_as}"))?;
                    return Ok(PreparedSource {
                        source,
                        announcement: None,
                        fallback: Some(LocalImage {
                            engine,
                            reference: image.to_owned(),
                        }),
                    });
                }
                LocalImageLookup::LocalOnly => {
                    let local = LocalImage {
                        engine,
                        reference: image.to_owned(),
                    };
                    let source = local_archive_source(connection, &local, progress)?;
                    return Ok(PreparedSource {
                        source,
                        announcement: None,
                        fallback: None,
                    });
                }
                LocalImageLookup::Absent => {}
            }
        }
        let source = registry_source(connection, image, request.registry)?;
        return Ok(PreparedSource {
            source,
            announcement: Some(Announcement::Registry {
                image: image.to_owned(),
            }),
            fallback: None,
        });
    }
    if let Some(archive) = request.archive {
        let source = archive_source(connection, archive, progress)?;
        return Ok(PreparedSource {
            source,
            announcement: None,
            fallback: None,
        });
    }
    Err("missing image or archive".into())
}

pub(super) fn announce(
    progress: &Progress,
    announcement: Option<&Announcement>,
    record: &Value,
) -> Result<()> {
    match announcement {
        Some(Announcement::Registry { image }) => announce_registry(progress, image, record),
        None => Ok(()),
    }
}

pub(super) fn create_source_snapshot(
    connection: &Connection,
    prepared: &mut PreparedSource,
    name: Option<&str>,
    progress: &Progress,
) -> Result<Value> {
    match create_snapshot(connection, &prepared.source, name) {
        Ok(record) => Ok(record),
        Err(error) => {
            if registry_refused(error.as_ref())
                && let Some(local) = prepared.fallback.take()
            {
                let source = local_archive_source(connection, &local, progress)?;
                prepared.source = source;
                prepared.announcement = None;
                return create_snapshot(connection, &prepared.source, name);
            }
            Err(error)
        }
    }
}

pub(super) fn fallback_snapshot(
    connection: &Connection,
    prepared: &mut PreparedSource,
    name: Option<&str>,
    error: Box<dyn std::error::Error>,
    progress: &Progress,
) -> Result<Value> {
    if !registry_refused(error.as_ref()) {
        return Err(error);
    }
    let Some(local) = prepared.fallback.take() else {
        return Err(error);
    };
    let source = local_archive_source(connection, &local, progress)?;
    prepared.source = source;
    prepared.announcement = None;
    create_snapshot(connection, &prepared.source, name)
}

fn registry_refused(error: &(dyn std::error::Error + 'static)) -> bool {
    const REFUSED: [&str; 3] = ["image_not_found", "registry_auth", "registry_unreachable"];
    if let Some(failure) = error.downcast_ref::<SnapshotFailure>() {
        return REFUSED.contains(&failure.code.as_str());
    }
    if let Some(api) = error.downcast_ref::<auth::ApiError>() {
        return api.code().is_some_and(|code| REFUSED.contains(&code));
    }
    false
}

fn detect_engine(requested: Option<&str>, path: Option<&OsStr>, timeout: Duration) -> Detection {
    if let Some(name) = requested {
        let Some(engine) = Engine::from_name(name) else {
            return Detection {
                running: None,
                stopped: Vec::new(),
                explicit: true,
            };
        };
        let running = find_program(engine.name(), path)
            .is_some_and(|program| probe(&program, engine.probe_args(), timeout));
        return Detection {
            running: running.then_some(engine),
            stopped: if running { Vec::new() } else { vec![engine] },
            explicit: true,
        };
    }
    let mut running = None;
    let mut stopped = Vec::new();
    for engine in Engine::ALL {
        let Some(program) = find_program(engine.name(), path) else {
            continue;
        };
        if probe(&program, engine.probe_args(), timeout) {
            if running.is_none() {
                running = Some(engine);
            }
        } else {
            stopped.push(engine);
        }
    }
    Detection {
        running,
        stopped,
        explicit: false,
    }
}

fn find_program(name: &str, path: Option<&OsStr>) -> Option<PathBuf> {
    let path = path?;
    std::env::split_paths(path)
        .map(|directory| {
            if directory.as_os_str().is_empty() {
                PathBuf::from(".")
            } else {
                directory
            }
            .join(name)
        })
        .find(|candidate| candidate.is_file())
}

fn probe(program: &Path, args: &[&str], timeout: Duration) -> bool {
    let Ok(mut child) = Command::new(program)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    else {
        return false;
    };
    let deadline = Instant::now() + timeout;
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return status.success(),
            Ok(None) => {}
            Err(_) => {
                if terminate(&mut child).is_err() {
                    return false;
                }
                return false;
            }
        }
        if Instant::now() >= deadline {
            if terminate(&mut child).is_err() {
                return false;
            }
            return false;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

fn terminate(child: &mut Child) -> io::Result<()> {
    match child.kill() {
        Ok(()) => {}
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error),
    }
    child.wait().map(|_| ())
}

fn dockerfile_engine(
    requested: Option<&str>,
    path: Option<&OsStr>,
    timeout: Duration,
) -> Result<Engine> {
    let detection = detect_engine(requested, path, timeout);
    match detection.running {
        Some(engine) => {
            print_stopped_warnings(&detection.stopped, engine);
            Ok(engine)
        }
        None if detection.explicit || !detection.stopped.is_empty() => {
            let engines = if detection.stopped.is_empty() {
                requested.and_then(Engine::from_name).into_iter().collect()
            } else {
                detection.stopped
            };
            Err(engine_stopped_error(&engines))
        }
        None => Err(no_engine_error()),
    }
}

fn image_engine(
    requested: Option<&str>,
    path: Option<&OsStr>,
    timeout: Duration,
) -> Result<Option<Engine>> {
    let detection = detect_engine(requested, path, timeout);
    match detection.running {
        Some(engine) => {
            print_stopped_warnings(&detection.stopped, engine);
            Ok(Some(engine))
        }
        None if detection.explicit => {
            let engines = if detection.stopped.is_empty() {
                requested.and_then(Engine::from_name).into_iter().collect()
            } else {
                detection.stopped
            };
            Err(engine_stopped_error(&engines))
        }
        None => Ok(None),
    }
}

fn stopped_warning(engine: Engine, chosen: Engine) -> String {
    format!(
        "warning: {} is installed but not running; using {}.",
        engine.name(),
        chosen.name()
    )
}

fn print_stopped_warnings(stopped: &[Engine], chosen: Engine) {
    for engine in stopped {
        eprintln!("{}", stopped_warning(*engine, chosen));
    }
}

fn no_engine_error() -> Box<dyn std::error::Error> {
    crate::refusal(
        "no_container_engine",
        NO_ENGINE_MESSAGE,
        NO_ENGINE_FIX,
        None,
    )
}

fn engine_stopped_error(engines: &[Engine]) -> Box<dyn std::error::Error> {
    let first = engines.first().copied().unwrap_or(Engine::Docker);
    let fix = engines
        .iter()
        .map(|engine| engine.start_command())
        .collect::<Vec<_>>()
        .join("\n  ");
    crate::refusal(
        "container_engine_stopped",
        format!("{} is installed but not running", first.name()),
        fix,
        None,
    )
}

fn build_failed_error(engine: Engine, code: i32) -> Box<dyn std::error::Error> {
    crate::refusal(
        "build_failed",
        format!("The {} build failed with exit code {code}", engine.name()),
        BUILD_FAILED_FIX,
        None,
    )
}

fn image_platform_error() -> Box<dyn std::error::Error> {
    crate::refusal(
        "image_platform",
        IMAGE_PLATFORM_MESSAGE,
        IMAGE_PLATFORM_FIX,
        None,
    )
}

fn build_emulation_warning(arm64_mac: bool) -> Option<&'static str> {
    arm64_mac.then_some(ARM64_MAC_WARNING)
}

fn program_for(engine: Engine) -> Result<PathBuf> {
    let path = crate::environment::environment()?.path.clone();
    find_program(engine.name(), path.as_deref())
        .ok_or_else(|| format!("{} is not on PATH", engine.name()).into())
}

fn build_dockerfile(
    connection: &Connection,
    engine: Engine,
    dockerfile: &str,
    context: Option<&str>,
    target: Option<&str>,
    build_args: &[String],
    progress: &Progress,
) -> Result<Value> {
    let dockerfile_path = Path::new(dockerfile);
    let (file, default_context) = if dockerfile_path.is_dir() {
        (
            dockerfile_path.join("Dockerfile"),
            dockerfile_path.to_path_buf(),
        )
    } else {
        let parent = dockerfile_path
            .parent()
            .filter(|parent| !parent.as_os_str().is_empty())
            .map_or_else(|| PathBuf::from("."), Path::to_path_buf);
        (dockerfile_path.to_path_buf(), parent)
    };
    let context = context.map_or(default_context, PathBuf::from);
    let tag = temporary_tag()?;
    progress.line(&format!("building with {} for linux/amd64", engine.name()))?;
    let program = program_for(engine)?;
    let mut command = Command::new(&program);
    command
        .arg("build")
        .arg("--platform")
        .arg("linux/amd64")
        .arg("-t")
        .arg(&tag)
        .arg("-f")
        .arg(&file);
    if let Some(target) = target {
        command.arg("--target").arg(target);
    }
    for argument in build_args {
        command.arg("--build-arg").arg(argument);
    }
    command.arg(&context);
    let status = run_build(&mut command)?;
    if !status.success() {
        return Err(build_failed_error(engine, status.code().unwrap_or(1)));
    }
    let upload = export_and_upload(connection, engine, &tag, true, progress)?;
    Ok(json!({ "kind": "archive", "upload": upload }))
}

fn run_build(command: &mut Command) -> Result<ExitStatus> {
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()?;
    let mut stdout = child.stdout.take();
    let reader = std::thread::spawn(move || -> io::Result<()> {
        if let Some(stdout) = stdout.as_mut() {
            let mut error = io::stderr().lock();
            io::copy(stdout, &mut error)?;
            error.flush()?;
        }
        Ok(())
    });
    let status = child.wait()?;
    match reader.join() {
        Ok(result) => result?,
        Err(_) => return Err("the build output reader stopped".into()),
    }
    Ok(status)
}

fn temporary_tag() -> Result<String> {
    let mut bytes = [0u8; 6];
    getrandom::fill(&mut bytes)?;
    let mut hex = String::with_capacity(12);
    for byte in bytes {
        write!(&mut hex, "{byte:02x}")?;
    }
    Ok(format!("si-build:{hex}"))
}

fn local_archive_source(
    connection: &Connection,
    local: &LocalImage,
    progress: &Progress,
) -> Result<Value> {
    progress.line(&format!(
        "{} → local image ({})",
        local.reference,
        local.engine.name()
    ))?;
    let upload = export_and_upload(connection, local.engine, &local.reference, false, progress)?;
    Ok(json!({ "kind": "archive", "upload": upload }))
}

fn export_and_upload(
    connection: &Connection,
    engine: Engine,
    reference: &str,
    temporary_tag: bool,
    progress: &Progress,
) -> Result<String> {
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("image.tar");
    let export_result = export_image(engine, reference, &path);
    let removal_result = if temporary_tag {
        remove_tag(engine, reference)
    } else {
        Ok(())
    };
    export_result?;
    removal_result?;
    let size = std::fs::metadata(&path)?.len();
    progress.update(&format!("saving image  {}", bytes_text(size)))?;
    if let Err(error) = verify_platform(&path) {
        progress.end_line()?;
        return Err(error);
    }
    upload_path(connection, &path, progress)
}

fn export_image(engine: Engine, reference: &str, output: &Path) -> Result<()> {
    let program = program_for(engine)?;
    let mut command = Command::new(&program);
    match engine {
        Engine::Docker => {
            command.arg("save");
            if docker_save_platform(&program) {
                command.arg("--platform").arg("linux/amd64");
            }
            command.arg(reference);
            run_export_to_file(&mut command, engine, "save", output)
        }
        Engine::Podman => {
            command
                .arg("save")
                .arg("--format")
                .arg("oci-archive")
                .arg(reference);
            run_export_to_file(&mut command, engine, "save", output)
        }
        Engine::Nerdctl => {
            command.arg("save").arg(reference);
            run_export_to_file(&mut command, engine, "save", output)
        }
        Engine::Container => {
            command
                .arg("image")
                .arg("save")
                .arg("--output")
                .arg(output)
                .arg(reference);
            run_export_command(&mut command, engine, "image save")
        }
        Engine::Buildah => {
            let archive = format!("oci-archive:{}", output.display());
            command.arg("push").arg(reference).arg(archive);
            run_export_command(&mut command, engine, "push")
        }
    }
}

fn run_export_to_file(
    command: &mut Command,
    engine: Engine,
    action: &str,
    output: &Path,
) -> Result<()> {
    let file = std::fs::File::create(output)?;
    let status = command
        .stdin(Stdio::null())
        .stdout(Stdio::from(file))
        .stderr(Stdio::inherit())
        .status()?;
    check_export_status(engine, action, status)
}

fn run_export_command(command: &mut Command, engine: Engine, action: &str) -> Result<()> {
    let status = command
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .status()?;
    check_export_status(engine, action, status)
}

fn check_export_status(engine: Engine, action: &str, status: ExitStatus) -> Result<()> {
    if status.success() {
        return Ok(());
    }
    Err(format!(
        "{} {action} failed with exit code {}",
        engine.name(),
        status.code().unwrap_or(1)
    )
    .into())
}

fn docker_save_platform(program: &Path) -> bool {
    let output = Command::new(program)
        .args(["version", "--format", "{{.Server.APIVersion}}"])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output();
    let Ok(output) = output else {
        return false;
    };
    if !output.status.success() {
        return false;
    }
    let text = String::from_utf8_lossy(&output.stdout);
    let text = text.trim();
    let mut parts = text.trim_start_matches('v').split('.');
    let major = parts.next().and_then(|part| part.parse::<u32>().ok());
    let minor = parts.next().and_then(|part| part.parse::<u32>().ok());
    match (major, minor) {
        (Some(major), Some(minor)) => major > 1 || (major == 1 && minor >= 48),
        _ => false,
    }
}

fn remove_tag(engine: Engine, tag: &str) -> Result<()> {
    let program = program_for(engine)?;
    let status = Command::new(&program)
        .args(engine.remove_args(tag))
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()?;
    if status.success() {
        return Ok(());
    }
    Err(format!(
        "{} could not remove {tag} (exit code {})",
        engine.name(),
        status.code().unwrap_or(1)
    )
    .into())
}

fn inspect_local_image(engine: Engine, reference: &str) -> Result<LocalImageLookup> {
    let program = program_for(engine)?;
    let output = Command::new(&program)
        .arg("image")
        .arg("inspect")
        .arg(reference)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output()?;
    if !output.status.success() {
        return Ok(LocalImageLookup::Absent);
    }
    let text = String::from_utf8_lossy(&output.stdout);
    let digests = repo_digests(&text);
    Ok(match matching_digest(reference, &digests) {
        Some(digest) => LocalImageLookup::RegistryDigest(digest),
        None => LocalImageLookup::LocalOnly,
    })
}

fn repo_digests(text: &str) -> Vec<String> {
    let Ok(value) = serde_json::from_str::<Value>(text) else {
        return Vec::new();
    };
    let record = value
        .as_array()
        .and_then(|items| items.first())
        .unwrap_or(&value);
    record
        .get("RepoDigests")
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |items| {
            items
                .iter()
                .filter_map(Value::as_str)
                .map(str::to_owned)
                .collect()
        })
}

fn matching_digest(reference: &str, digests: &[String]) -> Option<String> {
    let wanted = normalize_repository(repository_of(reference));
    let mut suffix = None;
    for entry in digests {
        let Some((repository, _)) = entry.split_once('@') else {
            continue;
        };
        let candidate = normalize_repository(repository);
        if candidate == wanted {
            return Some(entry.clone());
        }
        if suffix.is_none() && !wanted.contains('/') && candidate.ends_with(&format!("/{wanted}")) {
            suffix = Some(entry.clone());
        }
    }
    suffix
}

fn repository_of(reference: &str) -> &str {
    let reference = reference
        .split_once('@')
        .map_or(reference, |(repository, _)| repository);
    let last_slash = reference.rfind('/').map_or(0, |index| index + 1);
    let last = &reference[last_slash..];
    match last.rfind(':') {
        Some(colon) => &reference[..last_slash + colon],
        None => reference,
    }
}

fn normalize_repository(repository: &str) -> String {
    let mut normalized = repository.to_ascii_lowercase();
    for prefix in ["index.docker.io/", "docker.io/"] {
        if let Some(rest) = normalized.strip_prefix(prefix) {
            let rest = rest.to_owned();
            normalized = rest;
            break;
        }
    }
    if let Some(rest) = normalized.strip_prefix("library/") {
        let rest = rest.to_owned();
        if !rest.contains('/') {
            normalized = rest;
        }
    }
    normalized
}

fn verify_platform(path: &Path) -> Result<()> {
    if archive_platform(path)? == Some(("linux".to_owned(), "amd64".to_owned())) {
        Ok(())
    } else {
        Err(image_platform_error())
    }
}

fn archive_platform(path: &Path) -> Result<Option<(String, String)>> {
    let file = std::fs::File::open(path)?;
    let mut archive = tar::Archive::new(file);
    let mut manifest: Option<Value> = None;
    let mut index: Option<Value> = None;
    let mut entries: HashMap<String, Value> = HashMap::new();
    for entry in archive.entries()? {
        let mut entry = entry?;
        if !entry.header().entry_type().is_file() {
            continue;
        }
        let path_text = entry.path()?.to_string_lossy().into_owned();
        let name = path_text
            .strip_prefix("./")
            .unwrap_or(&path_text)
            .to_owned();
        let size = entry.header().size()?;
        let named = name == "manifest.json" || name == "index.json";
        let small = size <= 4 * 1024 * 1024
            && (Path::new(&name)
                .extension()
                .is_some_and(|extension| extension.eq_ignore_ascii_case("json"))
                || name.starts_with("blobs/"));
        if !named && !small {
            continue;
        }
        let mut content = Vec::new();
        entry.read_to_end(&mut content)?;
        let Ok(value) = serde_json::from_slice::<Value>(&content) else {
            continue;
        };
        if name == "manifest.json" {
            manifest = Some(value);
        } else if name == "index.json" {
            index = Some(value);
        } else {
            entries.insert(name, value);
        }
    }
    if let Some(manifest) = &manifest
        && let Some(config) = manifest
            .as_array()
            .and_then(|rows| rows.first())
            .and_then(|row| row.get("Config"))
            .and_then(Value::as_str)
    {
        let config = config.strip_prefix("./").unwrap_or(config);
        if let Some(value) = entries.get(config)
            && let Some(platform) = platform_of_config(value)
        {
            return Ok(Some(platform));
        }
    }
    if let Some(index) = &index
        && let Some(descriptor) = index
            .get("manifests")
            .and_then(Value::as_array)
            .and_then(|items| items.first())
    {
        if let Some(platform) = platform_of_descriptor(descriptor) {
            return Ok(Some(platform));
        }
        if let Some(manifest_digest) = descriptor.get("digest").and_then(Value::as_str)
            && let Some(manifest_blob) = entries.get(&blob_path(manifest_digest))
            && let Some(config_digest) = manifest_blob
                .get("config")
                .and_then(|config| config.get("digest"))
                .and_then(Value::as_str)
            && let Some(config) = entries.get(&blob_path(config_digest))
            && let Some(platform) = platform_of_config(config)
        {
            return Ok(Some(platform));
        }
    }
    Ok(None)
}

fn platform_of_config(value: &Value) -> Option<(String, String)> {
    let os = value.get("os").and_then(Value::as_str)?;
    let architecture = value.get("architecture").and_then(Value::as_str)?;
    Some((os.to_ascii_lowercase(), architecture.to_ascii_lowercase()))
}

fn platform_of_descriptor(descriptor: &Value) -> Option<(String, String)> {
    let platform = descriptor.get("platform")?;
    let os = platform.get("os").and_then(Value::as_str)?;
    let architecture = platform.get("architecture").and_then(Value::as_str)?;
    if os.is_empty() || architecture.is_empty() {
        return None;
    }
    Some((os.to_ascii_lowercase(), architecture.to_ascii_lowercase()))
}

fn blob_path(digest: &str) -> String {
    match digest.split_once(':') {
        Some((algorithm, hex)) => format!("blobs/{algorithm}/{hex}"),
        None => format!("blobs/{digest}"),
    }
}

struct SpooledArchive {
    path: PathBuf,
    _temporary: Option<NamedTempFile>,
    size: u64,
    sha256: String,
}

fn prepare_archive(archive: &str) -> Result<SpooledArchive> {
    if archive == "-" {
        let mut temporary = NamedTempFile::new()?;
        let (size, sha256) = spool(io::stdin().lock(), Some(&mut temporary))?;
        let path = temporary.path().to_path_buf();
        return Ok(SpooledArchive {
            path,
            _temporary: Some(temporary),
            size,
            sha256,
        });
    }
    let path = PathBuf::from(archive);
    let file = std::fs::File::open(&path)?;
    let (size, sha256) = spool(file, None)?;
    Ok(SpooledArchive {
        path,
        _temporary: None,
        size,
        sha256,
    })
}

fn spool(mut reader: impl Read, mut sink: Option<&mut NamedTempFile>) -> Result<(u64, String)> {
    let mut hasher = Sha256::new();
    let mut size = 0u64;
    let mut buffer = vec![0u8; 64 * 1024];
    loop {
        let read = reader.read(&mut buffer)?;
        if read == 0 {
            break;
        }
        size += read as u64;
        if size > MAX_ARCHIVE_BYTES {
            return Err(archive_too_large());
        }
        let chunk = buffer.get(..read).ok_or("invalid read length")?;
        hasher.update(chunk);
        if let Some(file) = sink.as_deref_mut() {
            file.write_all(chunk)?;
        }
    }
    let digest = hasher.finalize();
    let mut hex = String::with_capacity(digest.len() * 2);
    for byte in digest {
        write!(&mut hex, "{byte:02x}")?;
    }
    Ok((size, hex))
}

fn archive_too_large() -> Box<dyn std::error::Error> {
    crate::refusal(
        "archive_too_large",
        "The archive is larger than 5 GiB.",
        "Use a smaller image, or push it to a registry and use --image.",
        None,
    )
}

fn upload_archive(connection: &Connection, archive: &str, progress: &Progress) -> Result<String> {
    let spooled = prepare_archive(archive)?;
    upload_spooled(connection, &spooled, progress)
}

fn upload_path(connection: &Connection, path: &Path, progress: &Progress) -> Result<String> {
    let file = std::fs::File::open(path)?;
    let (size, sha256) = spool(file, None)?;
    let spooled = SpooledArchive {
        path: path.to_path_buf(),
        _temporary: None,
        size,
        sha256,
    };
    upload_spooled(connection, &spooled, progress)
}

fn upload_spooled(
    connection: &Connection,
    spooled: &SpooledArchive,
    progress: &Progress,
) -> Result<String> {
    let body = json!({ "size_bytes": spooled.size, "sha256": spooled.sha256 });
    let upload: Value = connection
        .checked_json(Method::POST, &connection.scoped("/uploads"), &body)?
        .body_json()?;
    let url = upload
        .get("url")
        .and_then(Value::as_str)
        .ok_or("the API did not return an upload URL")?;
    let file = std::fs::File::open(&spooled.path)?;
    let reader = UploadReader {
        inner: file,
        done: 0,
        total: spooled.size,
        progress: progress.clone(),
    };
    let mut request = connection
        .client
        .request(Method::PUT, url)
        .header("content-length", spooled.size.to_string());
    if let Some(headers) = upload.get("headers").and_then(Value::as_object) {
        for (name, value) in headers {
            if name.eq_ignore_ascii_case("content-length") {
                continue;
            }
            if let Some(value) = value.as_str() {
                request = request.header(name, value);
            }
        }
    }
    let response = request.body(Body::sized(reader, spooled.size)).send()?;
    if !response.status().is_success() {
        let status = response.status().as_u16();
        let text = response.text().unwrap_or_default();
        return Err(format!("the archive upload failed (HTTP {status}): {}", text.trim()).into());
    }
    progress.end_line()?;
    upload
        .get("id")
        .and_then(Value::as_str)
        .map(str::to_owned)
        .ok_or_else(|| "the API did not return an upload id".into())
}

struct UploadReader {
    inner: std::fs::File,
    done: u64,
    total: u64,
    progress: Progress,
}

impl Read for UploadReader {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let read = self.inner.read(buffer)?;
        if read > 0 {
            self.done += read as u64;
            let line = format!(
                "uploading  {} / {}",
                bytes_text(self.done),
                bytes_text(self.total)
            );
            self.progress.update(&line)?;
        }
        Ok(read)
    }
}

pub(super) enum WaitOutcome {
    Ready(Value),
    Interrupted,
}

#[allow(clippy::too_many_arguments)]
pub(super) fn wait_snapshot(
    connection: &Connection,
    initial: Value,
    timeout: Duration,
    progress: &Progress,
    started: Instant,
    next_hint: Option<&str>,
    failure_next: Option<&str>,
) -> Result<WaitOutcome> {
    let id = initial
        .get("id")
        .and_then(Value::as_str)
        .ok_or("the API did not return a snapshot id")?
        .to_owned();
    match initial.get("state").and_then(Value::as_str) {
        Some("ready") => return Ok(WaitOutcome::Ready(initial)),
        Some("failed") => return Err(snapshot_failure(&initial, &id, failure_next)),
        _ => {}
    }
    let stopped = Arc::new(AtomicBool::new(false));
    let signal = signal_hook::flag::register(signal_hook::consts::SIGINT, stopped.clone())?;
    let result = wait_loop(
        connection,
        initial,
        &id,
        timeout,
        progress,
        started,
        next_hint,
        failure_next,
        &stopped,
    );
    signal_hook::low_level::unregister(signal);
    result
}

#[allow(clippy::too_many_arguments)]
fn wait_loop(
    connection: &Connection,
    mut record: Value,
    id: &str,
    timeout: Duration,
    progress: &Progress,
    started: Instant,
    next_hint: Option<&str>,
    failure_next: Option<&str>,
    stopped: &AtomicBool,
) -> Result<WaitOutcome> {
    let deadline = Instant::now() + timeout;
    loop {
        if Instant::now() >= deadline {
            return Err(wait_timeout(&record, id, timeout));
        }
        let path = connection.scoped(&format!("/snapshots/{}", encode(id)));
        record = connection
            .checked(Method::GET, &path, vec![])?
            .body_json()?;
        match record.get("state").and_then(Value::as_str) {
            Some("ready") => {
                progress.end_line()?;
                let line = format!(
                    "snapshot {} ready in {}",
                    snapshot_name(&record),
                    duration_text(started.elapsed())
                );
                progress.line(&line)?;
                return Ok(WaitOutcome::Ready(record));
            }
            Some("failed") => {
                progress.end_line()?;
                return Err(snapshot_failure(&record, id, failure_next));
            }
            _ => {}
        }
        if let Some(phase) = record.get("phase").and_then(Value::as_str) {
            let line = phase_line(phase, record.get("progress"));
            progress.update(&line)?;
        }
        if stopped.load(Ordering::Relaxed) {
            progress.end_line()?;
            return Ok(interrupted(next_hint));
        }
        let remaining = deadline.saturating_duration_since(Instant::now());
        let slice = remaining.min(POLL_INTERVAL);
        if sleep_interruptible(slice, stopped) {
            progress.end_line()?;
            return Ok(interrupted(next_hint));
        }
    }
}

fn interrupted(next_hint: Option<&str>) -> WaitOutcome {
    eprintln!("stopped waiting; the snapshot keeps going");
    if let Some(next) = next_hint {
        eprintln!("next: {next}");
    }
    WaitOutcome::Interrupted
}

fn sleep_interruptible(duration: Duration, stopped: &AtomicBool) -> bool {
    let deadline = Instant::now() + duration;
    loop {
        if stopped.load(Ordering::Relaxed) {
            return true;
        }
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return false;
        }
        std::thread::sleep(remaining.min(Duration::from_millis(100)));
    }
}

fn phase_line(phase: &str, progress: Option<&Value>) -> String {
    let Some(progress) = progress else {
        return phase.to_owned();
    };
    let done = progress.get("done_bytes").and_then(Value::as_u64);
    let total = progress.get("total_bytes").and_then(Value::as_u64);
    match (done, total) {
        (Some(done), Some(total)) => {
            format!("{phase}  {} / {}", bytes_text(done), bytes_text(total))
        }
        (Some(done), None) => format!("{phase}  {}", bytes_text(done)),
        _ => phase.to_owned(),
    }
}

fn wait_timeout(record: &Value, id: &str, timeout: Duration) -> Box<dyn std::error::Error> {
    let name = record
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .unwrap_or(id);
    Box::new(Failure {
        message: format!(
            "Snapshot {name} is not ready after {} s.",
            timeout.as_secs()
        ),
        code: 75,
        error_code: Some("wait_timeout".into()),
        fix: "Wait longer or check its state.".into(),
        next: Some("si svm snapshot ls".into()),
    })
}

#[derive(Debug)]
pub(crate) struct SnapshotFailure {
    pub(crate) message: String,
    pub(crate) code: String,
    pub(crate) fix: String,
    pub(crate) detail: Option<String>,
    pub(crate) next: Option<String>,
    pub(crate) exit_code: u8,
}

impl std::fmt::Display for SnapshotFailure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl std::error::Error for SnapshotFailure {}

fn snapshot_failure(record: &Value, id: &str, next: Option<&str>) -> Box<dyn std::error::Error> {
    let name = record
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
        .unwrap_or(id);
    let code = record
        .get("error")
        .and_then(Value::as_str)
        .filter(|code| !code.is_empty())
        .unwrap_or("snapshot_failed");
    let detail = record
        .get("error_detail")
        .and_then(Value::as_str)
        .filter(|detail| !detail.is_empty())
        .map(str::to_owned);
    let exit_code = if code.ends_with("_not_found") || code == "image_not_found" {
        4
    } else if code == "registry_auth" {
        3
    } else {
        1
    };
    Box::new(SnapshotFailure {
        message: format!("Snapshot {name} failed."),
        code: code.to_owned(),
        fix: snapshot_fix(code).to_owned(),
        detail,
        next: next.map(str::to_owned),
        exit_code,
    })
}

fn snapshot_fix(code: &str) -> &'static str {
    match code {
        "image_not_found" => {
            "Check the name and tag, such as `postgres:17`; a private image needs a registry connection."
        }
        "image_platform" => "Use a tag built for linux/amd64.",
        "image_unsupported" => {
            "Use an image with a shell and libc, such as a `-slim` tag; `error_detail` names the reason."
        }
        "image_too_large" => "Use a smaller image; the limit is the disk of an SVM.",
        "registry_auth" => "Check the token and its pull scope, then recreate the connection.",
        "registry_unreachable" => "Try again later.",
        "upload_not_found" | "upload_mismatch" => "Upload the file again.",
        "upload_incomplete" => "Finish the PUT, then create the snapshot.",
        "not_supported_by_image" => "Use the default image.",
        "unknown_user" => "Name a user from `/etc/passwd`.",
        "connection_exists" => "Delete it first, or use it.",
        "snapshot_failed" => "Create a new snapshot.",
        _ => "Try again.",
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::{
        ARM64_MAC_WARNING, Engine, IMAGE_PLATFORM_FIX, IMAGE_PLATFORM_MESSAGE, NO_ENGINE_FIX,
        NO_ENGINE_MESSAGE, archive_platform, build_emulation_warning, build_failed_error,
        detect_engine, dockerfile_engine, engine_stopped_error, image_engine, image_platform_error,
        no_engine_error, stopped_warning, verify_platform,
    };
    use crate::Failure;
    use sha2::{Digest, Sha256};
    use std::{
        error::Error,
        fmt::Write as _,
        fs,
        os::unix::fs::PermissionsExt,
        path::Path,
        time::{Duration, Instant},
    };

    fn fake_engine(directory: &Path, name: &str, body: &str) -> Result<(), Box<dyn Error>> {
        let path = directory.join(name);
        fs::write(&path, format!("#!/bin/sh\n{body}\n"))?;
        let mut permissions = fs::metadata(&path)?.permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&path, permissions)?;
        Ok(())
    }

    fn failure_fields<'a>(
        error: &'a (dyn Error + 'static),
    ) -> Option<(&'a str, &'a str, Option<&'a str>)> {
        error.downcast_ref::<Failure>().map(|failure| {
            (
                failure.message.as_str(),
                failure.fix.as_str(),
                failure.error_code.as_deref(),
            )
        })
    }

    fn engine_result_fields(
        result: Result<Engine, Box<dyn Error>>,
    ) -> Option<(String, String, Option<String>)> {
        match result {
            Ok(_) => None,
            Err(error) => failure_fields(error.as_ref()).map(|(message, fix, code)| {
                (message.to_owned(), fix.to_owned(), code.map(str::to_owned))
            }),
        }
    }

    #[test]
    fn detection_and_engine_messages() -> Result<(), Box<dyn Error>> {
        let directory = tempfile::tempdir()?;
        let path = directory.path();
        let timeout = Duration::from_secs(1);

        let none = detect_engine(None, Some(path.as_os_str()), timeout);
        assert_eq!(none.running, None);
        assert_eq!(none.stopped, Vec::<Engine>::new());
        let error = dockerfile_engine(None, Some(path.as_os_str()), timeout);
        let fields = match error {
            Ok(_) => None,
            Err(error) => failure_fields(error.as_ref()).map(|(message, fix, code)| {
                (message.to_owned(), fix.to_owned(), code.map(str::to_owned))
            }),
        };
        assert_eq!(
            fields,
            Some((
                NO_ENGINE_MESSAGE.to_owned(),
                NO_ENGINE_FIX.to_owned(),
                Some("no_container_engine".to_owned())
            ))
        );

        fake_engine(path, "docker", "exit 1")?;
        let stopped = detect_engine(None, Some(path.as_os_str()), timeout);
        assert_eq!(stopped.running, None);
        assert_eq!(stopped.stopped, vec![Engine::Docker]);
        let result = dockerfile_engine(None, Some(path.as_os_str()), timeout);
        assert_eq!(
            engine_result_fields(result),
            Some((
                "docker is installed but not running".to_owned(),
                "Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start."
                    .to_owned(),
                Some("container_engine_stopped".to_owned())
            ))
        );
        let no_running_image = image_engine(None, Some(path.as_os_str()), timeout)?;
        assert_eq!(no_running_image, None);

        fs::remove_file(path.join("docker"))?;
        fake_engine(path, "docker", "exit 0")?;
        let running = detect_engine(None, Some(path.as_os_str()), timeout);
        assert_eq!(running.running, Some(Engine::Docker));
        assert_eq!(running.stopped, Vec::<Engine>::new());
        assert_eq!(
            dockerfile_engine(None, Some(path.as_os_str()), timeout)?,
            Engine::Docker
        );

        fake_engine(path, "podman", "exit 1")?;
        let two = detect_engine(None, Some(path.as_os_str()), timeout);
        assert_eq!(two.running, Some(Engine::Docker));
        assert_eq!(two.stopped, vec![Engine::Podman]);
        assert_eq!(
            stopped_warning(Engine::Podman, Engine::Docker),
            "warning: podman is installed but not running; using docker."
        );
        assert_eq!(
            dockerfile_engine(None, Some(path.as_os_str()), timeout)?,
            Engine::Docker
        );

        fs::remove_file(path.join("docker"))?;
        fake_engine(path, "docker", "exit 1")?;
        let result = dockerfile_engine(Some("docker"), Some(path.as_os_str()), timeout);
        assert_eq!(
            engine_result_fields(result),
            Some((
                "docker is installed but not running".to_owned(),
                "Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start."
                    .to_owned(),
                Some("container_engine_stopped".to_owned())
            ))
        );

        fs::remove_file(path.join("docker"))?;
        fs::remove_file(path.join("podman"))?;
        fake_engine(path, "docker", "while :; do :; done")?;
        let started = Instant::now();
        let hung = detect_engine(None, Some(path.as_os_str()), Duration::from_millis(50));
        assert_eq!(hung.running, None);
        assert_eq!(hung.stopped, vec![Engine::Docker]);
        assert!(started.elapsed() < Duration::from_secs(2));
        Ok(())
    }

    #[test]
    fn message_table_matches_the_spec() {
        let error = no_engine_error();
        assert_eq!(
            failure_fields(error.as_ref()),
            Some((
                NO_ENGINE_MESSAGE,
                NO_ENGINE_FIX,
                Some("no_container_engine")
            ))
        );
        let error = engine_stopped_error(&[Engine::Docker, Engine::Podman]);
        assert_eq!(
            failure_fields(error.as_ref()),
            Some((
                "docker is installed but not running",
                "Start Docker Desktop, OrbStack or Rancher Desktop, or run colima start.\n  podman machine start",
                Some("container_engine_stopped")
            ))
        );
        let error = build_failed_error(Engine::Docker, 1);
        assert_eq!(
            failure_fields(error.as_ref()),
            Some((
                "The docker build failed with exit code 1",
                "Fix the Dockerfile; the build output is above.",
                Some("build_failed")
            ))
        );
        let error = image_platform_error();
        assert_eq!(
            failure_fields(error.as_ref()),
            Some((
                IMAGE_PLATFORM_MESSAGE,
                IMAGE_PLATFORM_FIX,
                Some("image_platform")
            ))
        );
        assert_eq!(build_emulation_warning(true), Some(ARM64_MAC_WARNING));
        assert_eq!(build_emulation_warning(false), None);
        assert_eq!(
            stopped_warning(Engine::Podman, Engine::Docker),
            "warning: podman is installed but not running; using docker."
        );
    }

    fn write_tar(path: &Path, entries: &[(&str, Vec<u8>)]) -> Result<(), Box<dyn Error>> {
        let file = fs::File::create(path)?;
        let mut builder = tar::Builder::new(file);
        for (name, data) in entries {
            let mut header = tar::Header::new_gnu();
            header.set_size(data.len() as u64);
            header.set_mode(0o644);
            header.set_cksum();
            builder.append_data(&mut header, name, data.as_slice())?;
        }
        builder.finish()?;
        Ok(())
    }

    fn hex(bytes: &[u8]) -> Result<String, Box<dyn Error>> {
        let digest = Sha256::digest(bytes);
        let mut output = String::with_capacity(digest.len() * 2);
        for byte in digest {
            write!(&mut output, "{byte:02x}")?;
        }
        Ok(output)
    }

    #[test]
    fn exported_archive_platform_check() -> Result<(), Box<dyn Error>> {
        let directory = tempfile::tempdir()?;
        let docker = directory.path().join("docker.tar");
        let config = br#"{"os":"linux","architecture":"amd64"}"#.to_vec();
        let manifest = br#"[{"Config":"config.json"}]"#.to_vec();
        write_tar(
            &docker,
            &[("config.json", config), ("manifest.json", manifest)],
        )?;
        assert_eq!(
            archive_platform(&docker)?,
            Some(("linux".to_owned(), "amd64".to_owned()))
        );
        assert!(verify_platform(&docker).is_ok());

        let arm = directory.path().join("arm.tar");
        let config = br#"{"os":"linux","architecture":"arm64"}"#.to_vec();
        let manifest = br#"[{"Config":"config.json"}]"#.to_vec();
        write_tar(
            &arm,
            &[("config.json", config), ("manifest.json", manifest)],
        )?;
        let error = match verify_platform(&arm) {
            Ok(()) => None,
            Err(error) => Some(failure_fields(error.as_ref()).map(|(message, fix, code)| {
                (message.to_owned(), fix.to_owned(), code.map(str::to_owned))
            })),
        };
        assert_eq!(
            error,
            Some(Some((
                IMAGE_PLATFORM_MESSAGE.to_owned(),
                IMAGE_PLATFORM_FIX.to_owned(),
                Some("image_platform".to_owned())
            )))
        );

        let oci = directory.path().join("oci.tar");
        let config = br#"{"os":"linux","architecture":"amd64"}"#.to_vec();
        let config_digest = hex(&config)?;
        let config_descriptor = format!(
            r#"{{"mediaType":"application/vnd.oci.image.config.v1+json","digest":"sha256:{config_digest}","size":{}}}"#,
            config.len()
        );
        let manifest = format!(r#"{{"schemaVersion":2,"config":{config_descriptor},"layers":[]}}"#)
            .into_bytes();
        let manifest_digest = hex(&manifest)?;
        let index = format!(
            r#"{{"schemaVersion":2,"manifests":[{{"mediaType":"application/vnd.oci.image.manifest.v1+json","digest":"sha256:{manifest_digest}","size":{}}}]}}"#,
            manifest.len()
        )
        .into_bytes();
        let config_path = format!("blobs/sha256/{config_digest}");
        let manifest_path = format!("blobs/sha256/{manifest_digest}");
        write_tar(
            &oci,
            &[
                ("oci-layout", br#"{"imageLayoutVersion":"1.0.0"}"#.to_vec()),
                ("index.json", index),
                (config_path.as_str(), config),
                (manifest_path.as_str(), manifest),
            ],
        )?;
        assert_eq!(
            archive_platform(&oci)?,
            Some(("linux".to_owned(), "amd64".to_owned()))
        );
        assert!(verify_platform(&oci).is_ok());
        Ok(())
    }
}
