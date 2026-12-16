use crate::{Result, notice, telemetry};
use serde::{Deserialize, Serialize};
use std::{
    io::{self, Read},
    os::unix::process::CommandExt,
    process::{Command, Stdio},
    sync::mpsc::{self, RecvTimeoutError},
    time::{Duration, Instant},
};

const DEADLINE: Duration = Duration::from_secs(3);

/// The job of `si --background`: the update check, the telemetry event of the command, or both in one process.
#[derive(Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(super) enum Job {
    RefreshLatest,
    Telemetry {
        event: telemetry::Event,
    },
    RefreshLatestAndTelemetry {
        event: telemetry::Event,
    },
    TerminalCleanup {
        base: String,
        resource: Option<String>,
        name: String,
    },
}

/// Runs the job of `si --background`; the caller exits 0 even when a job fails or times out.
pub(super) fn run() -> Result<()> {
    let deadline = Instant::now() + DEADLINE;
    let Some(job) = read_job(deadline)? else {
        return Ok(());
    };
    match job {
        Job::RefreshLatest => notice::refresh_latest(deadline),
        Job::Telemetry { event } => {
            telemetry::deliver(&event);
            Ok(())
        }
        Job::RefreshLatestAndTelemetry { event } => {
            telemetry::deliver(&event);
            notice::refresh_latest(deadline)
        }
        Job::TerminalCleanup {
            base,
            resource,
            name,
        } => crate::terminal::cleanup_remote(&base, resource.as_deref(), &name),
    }
}

fn read_job(deadline: Instant) -> Result<Option<Job>> {
    let (sender, receiver) = mpsc::channel::<io::Result<String>>();
    let _reader = std::thread::spawn(move || {
        let mut text = String::new();
        let result = io::stdin().read_to_string(&mut text).map(|_| text);
        if let Err(error) = sender.send(result) {
            eprintln!("cannot read the background job: {error}");
        }
    });
    match receiver.recv_timeout(deadline.saturating_duration_since(Instant::now())) {
        Ok(result) => Ok(Some(serde_json::from_str(&result?)?)),
        Err(RecvTimeoutError::Timeout | RecvTimeoutError::Disconnected) => Ok(None),
    }
}

/// Starts the detached terminal cleanup in its own process group and returns without waiting.
pub(super) fn spawn_terminal_cleanup(base: &str, resource: Option<&str>, name: &str) -> Result<()> {
    spawn(&Job::TerminalCleanup {
        base: base.to_owned(),
        resource: resource.map(str::to_owned),
        name: name.to_owned(),
    })
}

/// Starts `si --background` in its own process group with the job on stdin, without waiting.
pub(super) fn spawn_background(job: &Job) {
    // The update check and telemetry are best effort: a failure to spawn must never fail the command that asked for it.
    if spawn(job).is_err() {}
}

fn spawn(job: &Job) -> Result<()> {
    let mut child = Command::new(std::env::current_exe()?)
        .arg("--background")
        .process_group(0)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()?;
    let stdin = child
        .stdin
        .take()
        .ok_or("the background process has no stdin")?;
    serde_json::to_writer(stdin, job)?;
    Ok(())
}
