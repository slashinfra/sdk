use crate::Result;
use std::{ffi::OsString, path::PathBuf, sync::OnceLock};

/// The environment variables of the process, read once in [`Environment::read`]. The `SI_TEST_*` values point the client at a local test
/// server and shorten its timeouts; only a debug build reads them.
pub struct Environment {
    pub si_config_dir: Option<PathBuf>,
    pub path: Option<OsString>,
    pub home: Option<PathBuf>,
    pub si_api_key: Option<String>,
    pub si_api_url: Option<String>,
    pub anthropic_api_key: Option<String>,
    pub openai_api_key: Option<String>,
    pub si_timing: Option<String>,
    pub si_diag: Option<String>,
    pub si_telemetry: Option<String>,
    pub si_telemetry_url: Option<String>,
    pub si_feedback_survey_id: Option<String>,
    pub do_not_track: Option<String>,
    pub no_color: bool,
    pub ci: Option<String>,
    pub agent: &'static str,
    pub ssh_connection: bool,
    pub ssh_tty: bool,
    pub si_test_download_origin: Option<String>,
    pub si_test_login_poll_ms: Option<u64>,
    pub si_test_login_window_ms: Option<u64>,
    pub si_test_svm_identity_path: Option<PathBuf>,
    pub si_test_now_ms: Option<u64>,
    pub si_test_reconnect_give_up_s: Option<u64>,
    pub si_test_liveness_s: Option<u64>,
    pub si_test_presence_s: Option<u64>,
    pub si_test_svm_origin: Option<String>,
}

static ENVIRONMENT: OnceLock<Environment> = OnceLock::new();

/// The process environment, read on the first call and shared by every later one.
pub fn environment() -> Result<&'static Environment> {
    if let Some(environment) = ENVIRONMENT.get() {
        return Ok(environment);
    }
    let value = Environment::read()?;
    Ok(ENVIRONMENT.get_or_init(|| value))
}

impl Environment {
    #[allow(clippy::disallowed_methods)]
    pub fn read() -> Result<Self> {
        Ok(Self {
            si_config_dir: std::env::var_os("SI_CONFIG_DIR").map(PathBuf::from),
            path: std::env::var_os("PATH"),
            home: std::env::var_os("HOME").map(PathBuf::from),
            si_api_key: text("SI_API_KEY", std::env::var_os("SI_API_KEY"))?,
            si_api_url: text("SI_API_URL", std::env::var_os("SI_API_URL"))?,
            anthropic_api_key: text("ANTHROPIC_API_KEY", std::env::var_os("ANTHROPIC_API_KEY"))?,
            openai_api_key: text("OPENAI_API_KEY", std::env::var_os("OPENAI_API_KEY"))?,
            si_timing: text("SI_TIMING", std::env::var_os("SI_TIMING"))?,
            si_diag: text("SI_DIAG", std::env::var_os("SI_DIAG"))?,
            si_telemetry: text("SI_TELEMETRY", std::env::var_os("SI_TELEMETRY"))?,
            si_telemetry_url: text("SI_TELEMETRY_URL", std::env::var_os("SI_TELEMETRY_URL"))?,
            si_feedback_survey_id: text(
                "SI_FEEDBACK_SURVEY_ID",
                std::env::var_os("SI_FEEDBACK_SURVEY_ID"),
            )?,
            do_not_track: text("DO_NOT_TRACK", std::env::var_os("DO_NOT_TRACK"))?,
            no_color: std::env::var_os("NO_COLOR").is_some_and(|value| !value.is_empty()),
            ci: text("CI", std::env::var_os("CI"))?,
            agent: agent(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty())),
            ssh_connection: std::env::var_os("SSH_CONNECTION").is_some(),
            ssh_tty: std::env::var_os("SSH_TTY").is_some(),
            si_test_download_origin: text(
                "SI_TEST_DOWNLOAD_ORIGIN",
                std::env::var_os("SI_TEST_DOWNLOAD_ORIGIN"),
            )?,
            si_test_login_poll_ms: integer(
                "SI_TEST_LOGIN_POLL_MS",
                std::env::var_os("SI_TEST_LOGIN_POLL_MS"),
            )?,
            si_test_login_window_ms: integer(
                "SI_TEST_LOGIN_WINDOW_MS",
                std::env::var_os("SI_TEST_LOGIN_WINDOW_MS"),
            )?,
            si_test_svm_identity_path: std::env::var_os("SI_TEST_SVM_IDENTITY_PATH")
                .map(PathBuf::from),
            si_test_now_ms: integer("SI_TEST_NOW_MS", std::env::var_os("SI_TEST_NOW_MS"))?,
            si_test_reconnect_give_up_s: integer(
                "SI_TEST_RECONNECT_GIVE_UP_S",
                std::env::var_os("SI_TEST_RECONNECT_GIVE_UP_S"),
            )?,
            si_test_liveness_s: integer(
                "SI_TEST_LIVENESS_S",
                std::env::var_os("SI_TEST_LIVENESS_S"),
            )?,
            si_test_presence_s: integer(
                "SI_TEST_PRESENCE_S",
                std::env::var_os("SI_TEST_PRESENCE_S"),
            )?,
            si_test_svm_origin: text("SI_TEST_SVM_ORIGIN", std::env::var_os("SI_TEST_SVM_ORIGIN"))?,
        })
    }
}

fn text(variable: &str, value: Option<OsString>) -> Result<Option<String>> {
    let Some(value) = value else {
        return Ok(None);
    };
    match value.into_string() {
        Ok(value) => Ok(Some(value)),
        Err(_) => Err(format!(
            "{variable} is not valid Unicode: set it to valid Unicode or unset it"
        )
        .into()),
    }
}

fn integer(variable: &str, value: Option<OsString>) -> Result<Option<u64>> {
    let Some(value) = text(variable, value)? else {
        return Ok(None);
    };
    match value.parse::<u64>() {
        Ok(number) => Ok(Some(number)),
        Err(_) => {
            Err(format!("{variable} is \"{value}\": set it to an integer or unset it").into())
        }
    }
}

/// The coding agent that runs this command, by the first variable that is set; `none` without one. A value is never read.
fn agent(is_set: impl Fn(&str) -> bool) -> &'static str {
    [
        ("CLAUDECODE", "claude-code"),
        ("CURSOR_AGENT", "cursor"),
        ("CODEX_THREAD_ID", "codex"),
        ("GEMINI_CLI", "gemini-cli"),
    ]
    .into_iter()
    .find(|(variable, _)| is_set(variable))
    .map_or("none", |(_, name)| name)
}
