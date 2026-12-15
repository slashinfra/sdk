//! Anonymous CLI telemetry: one event per command after it finished, and the command that shows or changes the choice.

use crate::{
    Result,
    commands::TelemetryCommand,
    config::{Config, read_config, write_config},
    environment::environment,
    json::write_json,
};
use reqwest::blocking::Client;
use serde_json::{Map, Value, json};
use std::{
    fmt::Write as _,
    io::{self, IsTerminal},
    sync::mpsc,
    time::{Duration, Instant},
};

/// The public, write-only project key that the website and dashboard already ship: it only allows sending events.
const POSTHOG_KEY: &str = "phc_p7xzyU9WyVWQpYCLmLzGS6nHV77rFDBEPUCfyd9KV3tZ";
const CAPTURE: &str = "https://eu.i.posthog.com/i/v0/e/";
const NOTICE: &str = "si sends anonymous usage data (command name, si version, OS, success) to improve the CLI. Turn it off: si telemetry off";
const DETAILS: &str = "Details: https://slashinfra.com/docs/reference/telemetry";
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
    pub(super) notice: bool,
}

/// The telemetry choice of this process and whether the install still has to show the notice.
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
        notice: !config.telemetry_notice,
    })
}

/// Prints the two notice lines once and records that they were shown.
pub(super) fn show_notice() -> Result<()> {
    eprintln!("{NOTICE}");
    eprintln!("{DETAILS}");
    let mut config = read_config()?;
    config.telemetry_notice = true;
    write_config(&config)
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
            let mut config = read_config()?;
            config.telemetry = Some(true);
            write_config(&config)?;
            println!("Telemetry is on.");
        }
        TelemetryCommand::Off => {
            let mut config = read_config()?;
            config.telemetry = Some(false);
            config.telemetry_id.clear();
            write_config(&config)?;
            println!("Telemetry is off.");
        }
    }
    Ok(0)
}

/// Sends the event of this run in a background thread with a one-second budget; every failure is dropped on purpose, because telemetry
/// must never delay a command, print, or change its exit code.
pub(super) fn send(state: &State, command: &str, code: u8, error: Option<&str>, started: Instant) {
    if !state.enabled {
        return;
    }
    let Ok(mut config) = read_config() else {
        return;
    };
    let Ok(distinct_id) = install_id(&mut config) else {
        return;
    };
    let mut properties = platform_properties();
    properties.insert("command".into(), json!(command));
    properties.insert("success".into(), json!(code == 0));
    if let Some(error) = error {
        properties.insert("error".into(), json!(error));
    }
    properties.insert("duration_ms".into(), json!(duration_ms(started)));
    properties.insert("distinct_id".into(), json!(distinct_id));
    properties.insert("$process_person_profile".into(), json!(false));
    properties.insert("$geoip_disable".into(), json!(true));
    capture("cli command", properties, BUDGET);
}

/// Sends one capture event and waits at most `budget` for it: the process may exit with the thread still in the request.
pub(super) fn capture(event: &'static str, properties: Map<String, Value>, budget: Duration) {
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        send_quietly(event, &properties, budget);
        if sender.send(()).is_err() {}
    });
    if receiver.recv_timeout(budget).is_err() {}
}

/// Sends one event and drops every error: telemetry is best effort and must never delay a command or change its output.
fn send_quietly(event: &'static str, properties: &Map<String, Value>, budget: Duration) {
    if post(event, properties, budget).is_err() {}
}

/// Sends one event synchronously, for `si feedback`, where the caller must know whether it arrived.
pub(super) fn post(event: &str, properties: &Map<String, Value>, timeout: Duration) -> Result<()> {
    let client = Client::builder()
        .timeout(timeout)
        .connect_timeout(timeout)
        .redirect(reqwest::redirect::Policy::none())
        .user_agent(crate::client::user_agent())
        .build()?;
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

/// The install id of the config, created and stored on the first event.
pub(super) fn install_id(config: &mut Config) -> Result<String> {
    if !config.telemetry_id.is_empty() {
        return Ok(config.telemetry_id.clone());
    }
    let id = uuid_v4()?;
    config.telemetry_id.clone_from(&id);
    write_config(config)?;
    Ok(id)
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn install_ids_are_uuid_v4() {
        let first = uuid_v4().unwrap_or_default();
        let second = uuid_v4().unwrap_or_default();
        assert_ne!(first, second);
        assert_eq!(first.len(), 36);
        assert_eq!(first.as_bytes().get(14), Some(&b'4'));
        assert!(matches!(
            first.as_bytes().get(19),
            Some(b'8' | b'9' | b'a' | b'b')
        ));
        assert!(
            first
                .chars()
                .all(|character| character == '-' || character.is_ascii_hexdigit())
        );
    }
}
