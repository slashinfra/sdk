use crate::{
    Result,
    client::Connection,
    commands::{Arguments, Command},
    config::set_api_url,
    environment::environment,
    json::{text, write_json},
    oauth::{
        self, AuthKind, Credentials, DeviceCodeResponse, Pending, PollResponse, TokenResponse,
    },
    timing::{Client, Response},
};
use reqwest::{Method, StatusCode};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::{
    io::{self, IsTerminal},
    time::{Duration, Instant},
};

pub(super) fn run(arguments: &Arguments) -> Result<u8> {
    match &arguments.command {
        Command::Login { .. } => login(arguments.json),
        Command::Logout { .. } => logout(arguments.json),
        Command::Whoami { .. } => whoami(arguments.json),
        Command::Create { .. }
        | Command::Ls { .. }
        | Command::Use { .. }
        | Command::Shell { .. }
        | Command::Exec(_)
        | Command::Cp { .. }
        | Command::Job { .. }
        | Command::Agent { .. }
        | Command::Port { .. }
        | Command::Ssh { .. }
        | Command::Rm { .. }
        | Command::Svm { .. }
        | Command::Snapshot { .. }
        | Command::Toolsets { .. }
        | Command::Org { .. }
        | Command::Feedback { .. }
        | Command::Telemetry { .. }
        | Command::Update { .. } => Err("not an authentication command".into()),
    }
}

fn login(json_output: bool) -> Result<u8> {
    let base = crate::client::api_base()?;
    let client = oauth::http_client(Duration::from_secs(30))?;
    let interactive = io::stdin().is_terminal() && io::stderr().is_terminal() && !json_output;
    let existing = oauth::read_credentials()?.filter(|credentials| {
        credentials.api_url.as_deref() == Some(base.as_str()) && credentials.login_id.is_some()
    });
    let now = oauth::now_seconds();
    let mut credentials = existing.unwrap_or_default();
    let pending_active = credentials
        .pending
        .as_ref()
        .is_some_and(|pending| pending.expires_at.unix() > now);
    let mut started_new = false;
    let mut initial_expires_in = 0;
    if !pending_active {
        let old_refresh = credentials.refresh_token.clone();
        let (fresh, expires_in) = begin_login(&client, &base, old_refresh)?;
        credentials = fresh;
        started_new = true;
        initial_expires_in = expires_in;
    }
    if started_new && !interactive {
        let pending = credentials
            .pending
            .clone()
            .ok_or("the login has no pending code; run si login")?;
        print_pending(json_output, &pending, initial_expires_in)?;
        return Ok(75);
    }
    if interactive {
        let pending = credentials
            .pending
            .clone()
            .ok_or("the login has no pending code; run si login")?;
        eprintln!(
            "Open {} in a browser and approve code {}.",
            pending.verification_uri_complete, pending.user_code
        );
        eprintln!("Waiting for the approval...");
        open_browser(&pending.verification_uri_complete)?;
    }
    poll_login(&client, &mut credentials, interactive, json_output, &base)
}

fn begin_login(
    client: &Client,
    base: &str,
    old_refresh: Option<String>,
) -> Result<(Credentials, u64)> {
    let discovery = oauth::discover(client, base)?;
    let code: DeviceCodeResponse = oauth::request_device_code(client, &discovery)?;
    let pending = Pending {
        device_code: code.device_code,
        user_code: code.user_code,
        verification_uri_complete: code.verification_uri_complete,
        expires_at: oauth::Timestamp::after_seconds(code.expires_in),
        interval: code.interval.max(1),
    };
    let credentials = Credentials {
        issuer: Some(discovery.issuer),
        token_endpoint: Some(discovery.token_endpoint),
        revocation_endpoint: discovery.revocation_endpoint,
        api_url: Some(base.to_owned()),
        login_id: Some(oauth::new_login_id()?),
        refresh_token: old_refresh,
        pending: Some(pending),
        ..Credentials::default()
    };
    let saved = credentials.clone();
    oauth::update_credentials(move |slot| {
        *slot = Some(saved);
        Ok(())
    })?;
    Ok((credentials, code.expires_in))
}

fn print_pending(json_output: bool, pending: &Pending, expires_in: u64) -> Result<()> {
    if json_output {
        write_json(&json!({
            "status": "pending",
            "verification_uri_complete": pending.verification_uri_complete,
            "user_code": pending.user_code,
            "expires_in": expires_in,
        }))?;
    } else {
        eprintln!(
            "Ask the user to open this link and approve code {}:\n{}\nThen run si login again.",
            pending.user_code, pending.verification_uri_complete
        );
    }
    Ok(())
}

fn print_still_pending(json_output: bool, pending: &Pending) -> Result<()> {
    if json_output {
        let remaining = pending.expires_at.remaining(oauth::now_seconds());
        write_json(&json!({
            "status": "pending",
            "verification_uri_complete": pending.verification_uri_complete,
            "user_code": pending.user_code,
            "expires_in": remaining,
        }))?;
    } else {
        eprintln!(
            "Still waiting for the user to approve code {}:\n{}\nRun si login again after the user approves.",
            pending.user_code, pending.verification_uri_complete
        );
    }
    Ok(())
}

fn poll_login(
    client: &Client,
    credentials: &mut Credentials,
    interactive: bool,
    json_output: bool,
    base: &str,
) -> Result<u8> {
    let pending = credentials
        .pending
        .clone()
        .ok_or("the login has no pending code; run si login")?;
    let token_endpoint = credentials
        .token_endpoint
        .clone()
        .ok_or("the credentials file has no token endpoint; run si login")?;
    let deadline = if interactive {
        None
    } else {
        Some(Instant::now() + Duration::from_millis(login_window_ms()?))
    };
    let mut interval = pending.interval.max(1);
    loop {
        let now = oauth::now_seconds();
        if pending.expires_at.passed(now) {
            return expire_pending(client, credentials, interactive, json_output, base);
        }
        match oauth::poll_device_token(client, &token_endpoint, &pending.device_code)? {
            PollResponse::Approved(tokens) => {
                return finish_login(client, base, credentials, tokens, json_output);
            }
            PollResponse::Denied => {
                clear_pending(credentials)?;
                return Err(login_denied());
            }
            PollResponse::Expired => {
                return expire_pending(client, credentials, interactive, json_output, base);
            }
            PollResponse::SlowDown => {
                interval = interval.saturating_add(5);
                if let Some(pending) = &mut credentials.pending
                    && pending.interval != interval
                {
                    pending.interval = interval;
                    let login_id = credentials.login_id.clone();
                    oauth::update_credentials(|slot| {
                        if let Some(saved) = slot
                            && saved.login_id == login_id
                            && let Some(pending) = &mut saved.pending
                        {
                            pending.interval = interval;
                        }
                        Ok(())
                    })?;
                }
            }
            PollResponse::Pending => (),
            PollResponse::Failed(failure) => {
                return Err(crate::failure(
                    format!("the login failed ({}); run si login", failure.describe()),
                    3,
                    None,
                ));
            }
        }
        let sleep_duration = Duration::from_millis(interval.saturating_mul(login_poll_unit_ms()?));
        if let Some(deadline) = deadline {
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                return still_pending(credentials, json_output);
            }
            if sleep_duration >= remaining {
                std::thread::sleep(remaining);
                return still_pending(credentials, json_output);
            }
        }
        std::thread::sleep(sleep_duration);
    }
}

fn still_pending(credentials: &Credentials, json_output: bool) -> Result<u8> {
    let pending = credentials
        .pending
        .as_ref()
        .ok_or("the login has no pending code; run si login")?;
    print_still_pending(json_output, pending)?;
    Ok(75)
}

fn expire_pending(
    client: &Client,
    credentials: &mut Credentials,
    interactive: bool,
    json_output: bool,
    base: &str,
) -> Result<u8> {
    if interactive {
        clear_pending(credentials)?;
        return Err("the login code expired; run si login".into());
    }
    let old_refresh = credentials.refresh_token.clone();
    let (fresh, expires_in) = begin_login(client, base, old_refresh)?;
    *credentials = fresh;
    let pending = credentials
        .pending
        .clone()
        .ok_or("the login has no pending code; run si login")?;
    print_pending(json_output, &pending, expires_in)?;
    Ok(75)
}

fn clear_pending(credentials: &mut Credentials) -> Result<()> {
    credentials.pending = None;
    credentials.refresh_token = None;
    credentials.email = None;
    credentials.org = None;
    credentials.role = None;
    let login_id = credentials.login_id.clone();
    oauth::update_credentials(|slot| {
        if let Some(saved) = slot
            && saved.login_id == login_id
        {
            saved.pending = None;
            saved.refresh_token = None;
            saved.email = None;
            saved.org = None;
            saved.role = None;
        }
        Ok(())
    })
}

fn finish_login(
    client: &Client,
    base: &str,
    credentials: &mut Credentials,
    tokens: TokenResponse,
    json_output: bool,
) -> Result<u8> {
    let refresh_token = tokens
        .refresh_token
        .ok_or("the authorization server did not return a refresh token; run si login")?;
    let identity = oauth::fetch_identity(client, base, &tokens.access_token)?;
    let email = identity
        .get("email")
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .ok_or("the API did not return the email of the login; run si whoami")?
        .to_owned();
    let role = identity
        .get("role")
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .ok_or("the API did not return the role of the login; run si whoami")?
        .to_owned();
    let org = identity
        .get("org_name")
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .or_else(|| {
            identity
                .get("org")
                .and_then(Value::as_str)
                .filter(|value| !value.is_empty())
        })
        .ok_or("the API did not return the organization of the login; run si whoami")?
        .to_owned();
    let old_refresh = credentials.refresh_token.clone();
    let revocation_endpoint = credentials.revocation_endpoint.clone();
    let login_id = credentials
        .login_id
        .clone()
        .ok_or("the login has no id; run si login")?;
    credentials.refresh_token = Some(refresh_token.clone());
    credentials.email = Some(email.clone());
    credentials.org = Some(org.clone());
    credentials.role = Some(role.clone());
    credentials.pending = None;
    let saved = credentials.clone();
    oauth::update_credentials(move |slot| {
        *slot = Some(saved);
        Ok(())
    })?;
    oauth::store_login_token(base, &login_id, &tokens.access_token, tokens.expires_in)?;
    set_api_url(base)?;
    if let Err(_error) =
        oauth::fetch_login_machines_token(client, base, &login_id, &tokens.access_token)
    {
        // The login succeeded; the machines token is fetched again at the first machine request.
    }
    if let Some(old_refresh) = old_refresh
        && old_refresh != refresh_token
        && let Some(endpoint) = revocation_endpoint
        && let Err(error) = oauth::revoke_token(client, &endpoint, &old_refresh)
    {
        eprintln!("could not revoke the previous login: {error}");
    }
    if json_output {
        write_json(&json!({
            "status": "logged_in",
            "email": email,
            "org": org,
            "role": role,
        }))?;
    } else {
        eprintln!("logged in as {email} (org {org})");
    }
    Ok(0)
}

fn login_denied() -> Box<dyn std::error::Error> {
    crate::failure(
        "the user denied the login; run si login to ask again",
        3,
        Some("access_denied"),
    )
}

fn login_poll_unit_ms() -> Result<u64> {
    if cfg!(debug_assertions) {
        Ok(environment()?.si_test_login_poll_ms.unwrap_or(1000))
    } else {
        Ok(1000)
    }
}

fn login_window_ms() -> Result<u64> {
    if cfg!(debug_assertions) {
        let environment = environment()?;
        if let Some(window) = environment.si_test_login_window_ms {
            return Ok(window);
        }
        // A test that shortens the poll interval shortens the 60 s window by the same factor.
        if let Some(unit) = environment.si_test_login_poll_ms {
            return Ok(60_000u64.saturating_mul(unit).saturating_div(1000));
        }
    }
    Ok(60_000)
}

fn logout(json_output: bool) -> Result<u8> {
    let Some(credentials) = oauth::read_credentials()? else {
        return not_logged_out(json_output);
    };
    let Some(refresh_token) = credentials.refresh_token.clone() else {
        oauth::delete_credentials()?;
        return not_logged_out(json_output);
    };
    let client = oauth::http_client(Duration::from_secs(30))?;
    let revoked = match &credentials.revocation_endpoint {
        Some(endpoint) => oauth::revoke_token(&client, endpoint, &refresh_token),
        None => Err("the credentials file has no revocation address".into()),
    };
    oauth::delete_credentials()?;
    match revoked {
        Ok(()) => {
            if json_output {
                write_json(&json!({"logged_out": true}))?;
            } else {
                eprintln!("logged out");
            }
            Ok(0)
        }
        Err(error) => Err(crate::failure(
            format!("logged out here; the server did not confirm the revoke ({error})"),
            1,
            None,
        )),
    }
}

fn not_logged_out(json_output: bool) -> Result<u8> {
    if json_output {
        write_json(&json!({"logged_out": true}))?;
    } else {
        eprintln!("not logged in");
    }
    Ok(0)
}

fn whoami(json_output: bool) -> Result<u8> {
    let connection = Connection::api(None)?;
    let kind = oauth::kind()?;
    let response = request(
        &connection.client,
        &Method::GET,
        &connection.base,
        None,
        "/whoami",
        None,
    )?;
    let body: Value = checked(response, "run si login")?.body_json()?;
    if json_output {
        write_json(&body)?;
        return Ok(0);
    }
    match kind {
        AuthKind::Login => {
            let email = text(&body, "email");
            let org = body
                .get("org_name")
                .and_then(Value::as_str)
                .filter(|value| !value.is_empty())
                .or_else(|| body.get("org").and_then(Value::as_str))
                .unwrap_or("-");
            let role = text(&body, "role");
            println!("{email} (org {org}, role {role})");
        }
        AuthKind::ApiKey => {
            let name = body
                .get("key")
                .and_then(|key| key.get("name"))
                .and_then(Value::as_str)
                .unwrap_or("-");
            let org = text(&body, "org");
            if let Some(permissions) = body.get("permissions").and_then(Value::as_array) {
                let permissions = permissions
                    .iter()
                    .filter_map(Value::as_str)
                    .collect::<Vec<_>>()
                    .join(", ");
                println!("key {name} (org {org}, permissions: {permissions})");
            } else {
                let role = text(&body, "role");
                println!("key {name} (org {org}, role {role})");
            }
        }
        AuthKind::Workload => {
            let svm = body.get("svm");
            let id = svm
                .and_then(|svm| svm.get("id"))
                .and_then(Value::as_str)
                .unwrap_or("-");
            let name = svm
                .and_then(|svm| svm.get("name"))
                .and_then(Value::as_str)
                .filter(|value| !value.is_empty())
                .unwrap_or(id);
            println!("svm {name} ({id})");
        }
    }
    Ok(0)
}

/// Opens `url` in the browser of a terminal user; a command whose stderr is not a terminal, or that runs over SSH,
/// only prints the URL.
pub(super) fn open_browser(url: &str) -> Result<()> {
    let environment = environment()?;
    if !io::stderr().is_terminal() || environment.ssh_connection || environment.ssh_tty {
        return Ok(());
    }
    let program = if cfg!(target_os = "macos") {
        "open"
    } else {
        "xdg-open"
    };
    match std::process::Command::new(program)
        .arg(url)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .spawn()
    {
        Ok(mut child) => {
            std::thread::spawn(move || {
                if let Err(error) = child.wait() {
                    eprintln!("cannot wait for the browser: {error}");
                }
            });
        }
        Err(error) => eprintln!("cannot open the browser: {error}; open the URL above"),
    }
    Ok(())
}

pub(super) fn check_login_response(
    headers: &oauth::AuthHeaders,
    response: Response,
) -> Result<Response> {
    if headers.login && oauth::is_invalid_token(response.status(), response.headers()) {
        return Err(oauth::expired_login_error());
    }
    Ok(response)
}

pub(super) const RETRY_ATTEMPTS: u32 = 5;
const MAX_RETRY_DELAY: Duration = Duration::from_secs(30);

/// Whether a response is retried: 429 was refused before the request ran, 503 only for an idempotent method.
pub(super) fn retryable_status(method: &Method, status: StatusCode) -> bool {
    status == StatusCode::TOO_MANY_REQUESTS
        || (status == StatusCode::SERVICE_UNAVAILABLE
            && matches!(*method, Method::GET | Method::PUT | Method::DELETE))
}

/// The wait of a retry: the Retry-After time (seconds or an HTTP date), capped at 30 s, or a short backoff.
pub(super) fn retry_delay(headers: &reqwest::header::HeaderMap, attempt: u32) -> Duration {
    let requested = headers
        .get("retry-after")
        .and_then(|value| value.to_str().ok())
        .and_then(|raw| {
            let raw = raw.trim();
            raw.parse::<f64>()
                .ok()
                .filter(|value| value.is_finite() && *value >= 0.0)
                .and_then(|seconds| Duration::try_from_secs_f64(seconds).ok())
                .or_else(|| {
                    chrono::DateTime::parse_from_rfc2822(raw).ok().map(|date| {
                        (date.with_timezone(&chrono::Utc) - chrono::Utc::now())
                            .to_std()
                            .unwrap_or(Duration::ZERO)
                    })
                })
        })
        .unwrap_or_else(|| Duration::from_millis(u64::from(attempt + 1) * 500));
    requested.min(MAX_RETRY_DELAY)
}

pub(super) fn request(
    client: &Client,
    method: &Method,
    base: &str,
    svm_resource: Option<&str>,
    path: &str,
    body: Option<&Value>,
) -> Result<Response> {
    let url = format!("{base}{path}");
    let mut token_refreshed = false;
    let mut attempt = 1;
    loop {
        let headers = oauth::auth_headers(client, svm_resource)?;
        let request = headers.apply(client.request(method.clone(), &url));
        let response = if let Some(body) = body {
            request.json(body)
        } else {
            request
        }
        .send()?;
        if !token_refreshed
            && oauth::is_invalid_token(response.status(), response.headers())
            && headers.invalidate()?
        {
            token_refreshed = true;
            continue;
        }
        let response = check_login_response(&headers, response)?;
        if attempt >= RETRY_ATTEMPTS || !retryable_status(method, response.status()) {
            return Ok(response);
        }
        let delay = retry_delay(response.headers(), attempt);
        drop(response);
        std::thread::sleep(delay);
        attempt += 1;
    }
}

#[derive(Deserialize)]
struct ApiErrorBody {
    error: String,
    code: Option<String>,
    field: Option<String>,
    toolset: Option<String>,
    fix: Option<String>,
    prevent: Option<String>,
    docs: Option<String>,
}

/// A refusal of the API: the catalog message, its code when it has one, the field it names, the fix, the permanent fix and the
/// docs page, and the hint of the call.
#[derive(Debug)]
pub(super) struct ApiError {
    message: String,
    code: Option<String>,
    field: Option<String>,
    /// The toolset of a `toolset_missing` refusal, whose fix names the command that adds it.
    toolset: Option<String>,
    /// The SVM that the command named, or None when it named none: the fix of a `toolset_missing` refusal prints it.
    svm: Option<String>,
    hint: String,
    /// The fix, the permanent fix and the docs page of the body; each has a fallback below.
    fix: Option<String>,
    prevent: Option<String>,
    docs: Option<String>,
    status: Option<StatusCode>,
}

impl ApiError {
    /// The catalog code of the refusal, such as `is_a_directory`.
    pub(super) fn code(&self) -> Option<&str> {
        self.code.as_deref()
    }

    /// The JSON answer of `--json`: the message, the code, the fix, the permanent fix and the docs page, and the field when it names one.
    pub(super) fn body(&self) -> Value {
        let mut body = json!({ "error": self.message, "code": &self.code, "fix": self.fix() });
        let Some(object) = body.as_object_mut() else {
            return body;
        };
        if let Some(field) = self.field.as_deref().filter(|value| !value.is_empty()) {
            object.insert("field".to_owned(), json!(field));
        }
        if let Some(prevent) = &self.prevent {
            object.insert("prevent".to_owned(), json!(prevent));
        }
        if let Some(docs) = self.docs() {
            object.insert("docs".to_owned(), json!(docs));
        }
        body
    }

    /// The immediate fix: the CLI's own command hint wins, then the fix that the API body sends.
    fn fix(&self) -> Option<String> {
        if let Some(line) = self.toolset_hint() {
            return Some(line);
        }
        if let Some(code) = self.code.as_deref() {
            if code == "unauthorized" {
                return Some("run `si login`, or set SI_API_KEY".into());
            }
            if code == "cli_outdated" {
                return Some("run `si update`".into());
            }
            if (code.ends_with("_not_found") || limit_hint(code).is_some()) && !self.hint.is_empty()
            {
                return Some(self.hint.clone());
            }
        }
        self.fix.clone()
    }

    /// The docs page: the page that the API body names, else the row of the code on the errors page.
    fn docs(&self) -> Option<String> {
        let code = self.code.as_deref()?;
        Some(
            self.docs
                .clone()
                .unwrap_or_else(|| crate::docs::error_page(code)),
        )
    }

    /// The one line of a `toolset_missing` refusal: the toolset to add and the command that adds it.
    fn toolset_hint(&self) -> Option<String> {
        if self.code.as_deref() != Some("toolset_missing") {
            return None;
        }
        let toolset = self.toolset.as_deref()?;
        let svm = self.svm.as_deref().unwrap_or("<svm>");
        Some(format!(
            "Add the {toolset} toolset with si toolsets {svm} <names>, then restart the SVM."
        ))
    }
}

impl std::fmt::Display for ApiError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{}", self.message)?;
        if let Some(code) = &self.code {
            write!(formatter, " ({code})")?;
            if let Some(field) = self.field.as_deref().filter(|value| !value.is_empty()) {
                write!(formatter, " [field: {field}]")?;
            }
        }
        let lines = [
            ("fix", self.fix()),
            ("prevent", self.prevent.clone()),
            ("docs", self.docs()),
        ];
        for (label, value) in lines {
            if let Some(value) = value {
                write!(formatter, "\n  {label}: {value}")?;
            }
        }
        Ok(())
    }
}

impl std::error::Error for ApiError {}

/// Parses a JSON answer here, so a body that is not JSON carries the client code `invalid_response`.
pub(super) trait JsonBody {
    fn body_json<T: DeserializeOwned>(self) -> Result<T>;
}

impl JsonBody for Response {
    fn body_json<T: DeserializeOwned>(self) -> Result<T> {
        let status = self.status();
        let content_type = self
            .headers()
            .get(reqwest::header::CONTENT_TYPE)
            .and_then(|value| value.to_str().ok())
            .map_or_else(|| "no content type".to_owned(), str::to_owned);
        let body = self.text()?;
        serde_json::from_str(&body).map_err(|_error| -> Box<dyn std::error::Error> {
            Box::new(ApiError {
                message: format!(
                    "The API answered HTTP {} with a body that is not JSON ({content_type}).",
                    status.as_u16()
                ),
                code: Some("invalid_response".to_owned()),
                field: None,
                toolset: None,
                svm: None,
                hint: String::new(),
                fix: None,
                prevent: None,
                docs: None,
                status: Some(status),
            })
        })
    }
}

pub(super) fn checked(response: Response, hint: &str) -> Result<Response> {
    if response.status().is_success() {
        return Ok(response);
    }
    if response.status().is_redirection() {
        return Err(error_of_redirect(&response));
    }
    let status = response.status();
    // A command request of an SVM host cannot ask for JSON (it would change `/bin/bash`'s result format), so the host answers a refusal as
    // `<message> (<code>)` text with the code in `x-si-error`.
    let code = response
        .headers()
        .get("x-si-error")
        .and_then(|value| value.to_str().ok())
        .map(str::to_owned);
    let body = response.text()?;
    match code {
        Some(code) if serde_json::from_str::<ApiErrorBody>(body.trim()).is_err() => {
            Err(error_of_text(status, &body, code, hint))
        }
        _ => Err(error_of_status(status, &body, hint)),
    }
}

/// The most body text that an error prints, so an access gate's HTML page never floods a terminal.
const BODY_LIMIT: usize = 200;

fn clip_body(text: &str) -> String {
    text.chars().take(BODY_LIMIT).collect()
}

/// The error of a redirect answer: an access gate or proxy answered instead of the SlashInfra API.
fn error_of_redirect(response: &Response) -> Box<dyn std::error::Error> {
    let status = response.status();
    let message = redirect_target(response).map_or_else(
        || {
            format!(
                "The API answered with a redirect (HTTP {}) to no valid address.",
                status.as_u16()
            )
        },
        |target| format!("The API answered with a redirect to {target}."),
    );
    Box::new(ApiError {
        message,
        code: Some("unexpected_redirect".to_owned()),
        field: None,
        toolset: None,
        svm: None,
        hint: String::new(),
        fix: Some(
            "Check SI_API_URL: an access gate or another server answered instead of the SlashInfra API."
                .to_owned(),
        ),
        prevent: None,
        docs: Some(crate::docs::cli_page(None)),
        status: Some(status),
    })
}

/// The full origin of a redirect's `Location`, resolved against the request when it is relative.
fn redirect_target(response: &Response) -> Option<String> {
    let location = response
        .headers()
        .get(reqwest::header::LOCATION)?
        .to_str()
        .ok()?;
    if location.is_empty() {
        return None;
    }
    let target = response.url().join(location).ok()?;
    let host = target.host_str()?;
    Some(match target.port() {
        Some(port) => format!("{}://{host}:{port}", target.scheme()),
        None => format!("{}://{host}", target.scheme()),
    })
}

/// The error of a plain-text refusal whose code is in `x-si-error`: the text without its trailing ` (<code>)`, so it prints once.
fn error_of_text(
    status: StatusCode,
    body: &str,
    code: String,
    hint: &str,
) -> Box<dyn std::error::Error> {
    let text = body.trim();
    let message = text
        .strip_suffix(&format!("({code})"))
        .map_or(text, str::trim_end);
    let hint = limit_hint(&code).unwrap_or(hint);
    Box::new(ApiError {
        message: clip_body(message),
        code: Some(code),
        field: None,
        toolset: None,
        svm: None,
        hint: hint.to_owned(),
        fix: None,
        prevent: None,
        docs: None,
        status: Some(status),
    })
}

/// The one error of an API body: the catalog message and code, the field when it names one, and the hint of the call.
pub(super) fn error_of(body: &str, hint: &str) -> Box<dyn std::error::Error> {
    error_of_status(StatusCode::OK, body, hint)
}

/// The hint of a plan-limit refusal: it names the commands that free a slot, so it replaces the hint of the calling command.
const LIMIT_HINTS: [(&str, &str); 6] = [
    ("svm_limit", "run si ls, then si rm <svm>"),
    (
        "snapshot_limit",
        "run si snapshot ls, then si snapshot rm <snapshot>",
    ),
    (
        "project_limit",
        "run si org project ls, then si org project rm <project>",
    ),
    (
        "schedule_limit",
        "run si svm schedule ls, then si svm schedule rm <schedule>",
    ),
    ("port_limit", "run si port ls, then si port close <port>"),
    (
        "ssh_key_limit",
        "run si org ssh-key ls, then si org ssh-key rm <key>",
    ),
];

fn limit_hint(code: &str) -> Option<&'static str> {
    LIMIT_HINTS
        .iter()
        .find(|(name, _)| *name == code)
        .map(|(_, hint)| *hint)
}

fn error_of_status(status: StatusCode, body: &str, hint: &str) -> Box<dyn std::error::Error> {
    match serde_json::from_str::<ApiErrorBody>(body.trim()) {
        Ok(ApiErrorBody {
            error,
            code,
            field,
            toolset,
            fix,
            prevent,
            docs,
        }) => {
            let hint = code.as_deref().and_then(limit_hint).unwrap_or(hint);
            Box::new(ApiError {
                message: clip_body(&error),
                code,
                field,
                toolset,
                svm: None,
                hint: hint.to_owned(),
                fix,
                prevent,
                docs,
                status: Some(status),
            })
        }
        Err(_) => Box::new(ApiError {
            message: "the request failed (internal)".to_owned(),
            code: None,
            field: None,
            toolset: None,
            svm: None,
            hint: hint.to_owned(),
            fix: None,
            prevent: None,
            docs: None,
            status: Some(status),
        }),
    }
}

/// The hint of a `toolset_missing` refusal names the SVM that the command named, when it named one.
pub(super) fn naming_svm(
    mut error: Box<dyn std::error::Error>,
    svm: Option<&str>,
) -> Box<dyn std::error::Error> {
    if let Some(api) = error.downcast_mut::<ApiError>() {
        api.svm = svm.map(String::from);
    }
    error
}

/// A 404 of an SVM host names the SVM that the connection resolved, not the internal body of the host.
pub(super) fn svm_not_found(reference: &str) -> Box<dyn std::error::Error> {
    Box::new(ApiError {
        message: format!("SVM {reference} not found; run si ls"),
        code: None,
        field: None,
        toolset: None,
        svm: None,
        hint: String::new(),
        fix: None,
        prevent: None,
        docs: None,
        status: Some(StatusCode::NOT_FOUND),
    })
}

/// The exit code of a failure: usage, authentication, absence, limits, retryable conditions and deadlines have their own.
pub(super) fn exit_code(error: &(dyn std::error::Error + 'static)) -> u8 {
    if let Some(failure) = error.downcast_ref::<crate::Failure>() {
        return failure.code;
    }
    if let Some(api) = error.downcast_ref::<ApiError>() {
        if let Some(code) = &api.code {
            // A plan limit is a `*_limit` conflict; `invalid_limit` is a bad page size (400).
            if code.ends_with("_limit") && api.status.is_some_and(|status| status.as_u16() == 409) {
                return 5;
            }
            if code == "not_found" || code.ends_with("_not_found") {
                return 4;
            }
            if code == "wait_timeout" {
                return 124;
            }
            if code == "unauthorized" || code.starts_with("forbidden") {
                return 3;
            }
        }
        if let Some(status) = api.status {
            return match status.as_u16() {
                401 | 403 => 3,
                404 => 4,
                402 => 5,
                408 => 124,
                429 | 503 => 75,
                _ => 1,
            };
        }
        return 1;
    }
    if error
        .downcast_ref::<reqwest::Error>()
        .is_some_and(reqwest::Error::is_timeout)
    {
        return 124;
    }
    let message = error.to_string();
    if message.starts_with("not logged in") {
        3
    } else if message.starts_with("connection lost:") {
        75
    } else {
        1
    }
}

#[cfg(test)]
mod tests {
    use super::{retry_delay, retryable_status};
    use reqwest::{
        Method, StatusCode,
        header::{HeaderMap, HeaderValue},
    };
    use std::time::Duration;

    #[test]
    fn retry_delay_is_capped_and_rate_limits_are_status_limited() {
        let mut headers = HeaderMap::new();
        headers.insert("retry-after", HeaderValue::from_static("120"));
        assert_eq!(retry_delay(&headers, 1), Duration::from_secs(30));
        assert!(retryable_status(
            &Method::POST,
            StatusCode::TOO_MANY_REQUESTS
        ));
        assert!(!retryable_status(
            &Method::POST,
            StatusCode::SERVICE_UNAVAILABLE
        ));
        assert!(retryable_status(
            &Method::GET,
            StatusCode::SERVICE_UNAVAILABLE
        ));
        assert!(retryable_status(
            &Method::DELETE,
            StatusCode::SERVICE_UNAVAILABLE
        ));
    }
}
