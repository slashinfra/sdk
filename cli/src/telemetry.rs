//! Anonymous CLI telemetry: one event per command after it finished, and the command that shows or changes the choice.

use crate::{
    Result,
    commands::TelemetryCommand,
    config::{read_config, update_config},
    environment::environment,
    json::write_json,
    timing::Client,
};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use std::{
    fmt::Write as _,
    io::{self, IsTerminal},
    time::{Duration, Instant},
};

/// The public, write-only project key that the website and dashboard already ship: it only allows sending events.
const POSTHOG_KEY: &str = "phc_p7xzyU9WyVWQpYCLmLzGS6nHV77rFDBEPUCfyd9KV3tZ";
const CAPTURE: &str = "https://eu.i.posthog.com/i/v0/e/";
const BUDGET: Duration = Duration::from_secs(1);

/// Why telemetry is off; the three switches are checked in this order.
#[derive(Clone, Copy)]
pub(super) enum Reason {
    Config,
    Environment,
    DoNotTrack,
}

impl Reason {
    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Config => "config",
            Self::Environment => "SI_TELEMETRY",
            Self::DoNotTrack => "DO_NOT_TRACK",
        }
    }
}

pub(super) struct State {
    pub(super) enabled: bool,
    pub(super) reason: Option<Reason>,
}

/// The telemetry choice of this process. The installer prints the notice once; the CLI never does.
pub(super) fn state() -> Result<State> {
    let config = read_config()?;
    let environment = environment()?;
    let reason =
        if config.telemetry == Some(false) {
            Some(Reason::Config)
        } else if environment.si_telemetry.as_deref().is_some_and(|value| {
            matches!(value.to_ascii_lowercase().as_str(), "0" | "false" | "off")
        }) {
            Some(Reason::Environment)
        } else if environment
            .do_not_track
            .as_deref()
            .is_some_and(|value| !value.is_empty() && value != "0")
        {
            Some(Reason::DoNotTrack)
        } else {
            None
        };
    Ok(State {
        enabled: reason.is_none(),
        reason,
    })
}

/// `si telemetry status`, `on` and `off`.
pub(super) fn run(command: &TelemetryCommand, as_json: bool) -> Result<u8> {
    match command {
        TelemetryCommand::Status => {
            let state = state()?;
            if as_json {
                write_json(&json!({
                    "enabled": state.enabled,
                    "reason": state.reason.map(Reason::name),
                }))?;
            } else if let Some(reason) = state.reason {
                println!("off ({})", reason.name());
            } else {
                println!("on");
            }
        }
        TelemetryCommand::On => {
            update_config(|config| {
                config.telemetry = Some(true);
                Ok(())
            })?;
            println!("Telemetry is on.");
        }
        TelemetryCommand::Off => {
            update_config(|config| {
                config.telemetry = Some(false);
                config.telemetry_id.clear();
                Ok(())
            })?;
            println!("Telemetry is off.");
        }
    }
    Ok(0)
}

/// One telemetry event, serialized into the detached background job.
#[derive(Deserialize, Serialize)]
pub(super) struct Event {
    pub(super) event: String,
    pub(super) properties: Map<String, Value>,
}

/// Builds the event of this run; every failure is dropped on purpose, because telemetry must never delay a command, print, or change
/// its exit code.
pub(super) fn event(
    state: &State,
    command: &str,
    code: u8,
    error: Option<&str>,
    started: Instant,
) -> Option<Event> {
    if !state.enabled || !counts().unwrap_or(false) {
        return None;
    }
    let Ok(distinct_id) = install_id() else {
        return None;
    };
    let mut properties = platform_properties();
    properties.insert("command".into(), json!(command));
    properties.insert("success".into(), json!(code == 0));
    if let Some(error) = error {
        properties.insert("error".into(), json!(error));
    }
    properties.insert("duration_ms".into(), json!(duration_ms(started)));
    properties.insert(
        "agent".into(),
        json!(environment().map_or("none", |environment| environment.agent)),
    );
    properties.insert("distinct_id".into(), json!(distinct_id));
    properties.insert("$process_person_profile".into(), json!(false));
    properties.insert("$geoip_disable".into(), json!(true));
    Some(Event {
        event: "cli command".into(),
        properties,
    })
}

/// Sends one event and drops every error: telemetry is best effort and must never delay a command or change its output.
pub(super) fn deliver(event: &Event) {
    if post(&event.event, &event.properties, BUDGET).is_err() {}
}

/// Sends one event synchronously, for `si feedback`, where the caller must know whether it arrived.
pub(super) fn post(event: &str, properties: &Map<String, Value>, timeout: Duration) -> Result<()> {
    let client = Client::build(
        reqwest::blocking::Client::builder()
            .timeout(timeout)
            .connect_timeout(timeout)
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(crate::client::user_agent()),
        false,
    )?;
    let body = json!({
        "api_key": POSTHOG_KEY,
        "event": event,
        "properties": properties,
    });
    let response = client.post(endpoint()?).json(&body).send()?;
    if !response.status().is_success() {
        return Err(format!("the capture endpoint answered {}", response.status()).into());
    }
    Ok(())
}

/// The properties that both events carry.
pub(super) fn platform_properties() -> Map<String, Value> {
    let mut properties = Map::new();
    properties.insert("version".into(), json!(env!("CARGO_PKG_VERSION")));
    properties.insert("os".into(), json!(std::env::consts::OS));
    properties.insert("arch".into(), json!(std::env::consts::ARCH));
    properties.insert("ci".into(), json!(ci()));
    properties.insert("interactive".into(), json!(io::stdout().is_terminal()));
    properties
}

/// Whether this run is use of the public service: a local or test API is not, unless a person chose where its events go.
fn counts() -> Result<bool> {
    Ok(environment()?.si_telemetry_url.is_some()
        || crate::client::api_base()? == crate::client::PUBLIC_API)
}

/// The install id of the config, created and stored on the first event. SVMs and CI jobs come and go, so each kind shares one id.
fn install_id() -> Result<String> {
    if crate::oauth::is_svm()? {
        return Ok("svm".into());
    }
    if ci() {
        return Ok("ci".into());
    }
    update_config(|config| {
        if !config.telemetry_id.is_empty() {
            return Ok(config.telemetry_id.clone());
        }
        let id = uuid_v4()?;
        config.telemetry_id.clone_from(&id);
        Ok(id)
    })
}

fn endpoint() -> Result<String> {
    Ok(environment()?
        .si_telemetry_url
        .clone()
        .unwrap_or_else(|| CAPTURE.into()))
}

fn ci() -> bool {
    environment().is_ok_and(|environment| {
        environment
            .ci
            .as_deref()
            .is_some_and(|value| value != "false" && value != "0")
    })
}

fn duration_ms(started: Instant) -> u64 {
    u64::try_from(started.elapsed().as_millis()).unwrap_or(u64::MAX)
}

pub(super) fn uuid_v4() -> Result<String> {
    let mut bytes = [0_u8; 16];
    getrandom::fill(&mut bytes)?;
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    let mut id = String::with_capacity(36);
    for (index, byte) in bytes.iter().enumerate() {
        if matches!(index, 4 | 6 | 8 | 10) {
            id.push('-');
        }
        write!(id, "{byte:02x}")?;
    }
    Ok(id)
}
