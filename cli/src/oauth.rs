//! OAuth 2.1 credentials of `si`: the 0600 credentials file, discovery, the device/refresh/exchange/client-credentials/JWT-bearer wire
//! calls, and the per-request `Authorization` header for logins, API keys and SVM workload tokens.

use crate::{
    Result,
    auth::JsonBody,
    config::{config_directory, write_private_json},
    environment::environment,
    guest::SVM_IDENTITY_PATH,
    timing::{self, Client, RequestBuilder, Response},
};
use base64ct::{Base64, Encoding};
use reqwest::StatusCode;
use serde::{Deserialize, Deserializer, Serialize, Serializer, de};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    io,
    os::unix::fs::OpenOptionsExt,
    path::{Path, PathBuf},
    sync::{Mutex, OnceLock},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

const DEVICE_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:device_code";
const TOKEN_EXCHANGE_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:token-exchange";
const JWT_BEARER_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:jwt-bearer";
const ACCESS_TOKEN_TYPE: &str = "urn:ietf:params:oauth:token-type:access_token";
const LOGIN_SCOPE: &str = "offline_access si:owner";
const REFRESH_MARGIN_SECONDS: i64 = 60;
const DEFAULT_EXPIRES_IN: u64 = 900;

/// An absolute time in Unix seconds, written as an RFC 3339 UTC string. Reading also accepts an integer of seconds (or milliseconds) so a
/// hand-edited credentials file still works.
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

/// One exchanged token cached for an SVM host resource, expired 60 s before its `expires_at`.
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct ResourceToken {
    pub(super) access_token: String,
    pub(super) expires_at: Timestamp,
}

/// The device login waiting for approval in agent mode.
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Pending {
    pub(super) device_code: String,
    pub(super) user_code: String,
    pub(super) verification_uri_complete: String,
    pub(super) expires_at: Timestamp,
    #[serde(default = "default_interval")]
    pub(super) interval: u64,
}

fn default_interval() -> u64 {
    5
}

/// `~/.config/si/credentials.json` (or `$SI_CONFIG_DIR/credentials.json`): the OAuth login state. Every field is optional.
#[derive(Clone, Default, Serialize, Deserialize)]
pub(super) struct Credentials {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) issuer: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) token_endpoint: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) revocation_endpoint: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) access_token: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) access_expires_at: Option<Timestamp>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) refresh_token: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) email: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) org: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) role: Option<String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(super) svm_tokens: BTreeMap<String, ResourceToken>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) pending: Option<Pending>,
}

pub(super) fn credentials_path() -> Result<PathBuf> {
    Ok(config_directory()?.join("credentials.json"))
}

pub(super) fn lock_credentials() -> Result<std::fs::File> {
    let path = credentials_path()?;
    let directory = path.parent().ok_or("credentials path has no directory")?;
    std::fs::create_dir_all(directory)?;
    let lock = std::fs::OpenOptions::new()
        .create(true)
        .read(true)
        .write(true)
        .truncate(false)
        .mode(0o600)
        .open(directory.join("credentials.lock"))?;
    lock.lock()?;
    Ok(lock)
}

pub(super) fn read_credentials() -> Result<Option<Credentials>> {
    let started = timing::started();
    let result = read_credentials_file();
    if let Some(started) = started {
        timing::emit("config", None, started, json!({}));
    }
    result
}

fn read_credentials_file() -> Result<Option<Credentials>> {
    let path = credentials_path()?;
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    serde_json::from_str(&text).map(Some).map_err(|error| {
        format!(
            "credentials file {} is not valid JSON ({error}); run si login",
            path.display()
        )
        .into()
    })
}

pub(super) fn write_credentials(credentials: &Credentials) -> Result<()> {
    write_private_json(&credentials_path()?, credentials)
}

pub(super) fn delete_credentials() -> Result<()> {
    match std::fs::remove_file(credentials_path()?) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

pub(super) fn update_credentials<T>(
    change: impl FnOnce(&mut Credentials) -> Result<T>,
) -> Result<T> {
    let _lock = lock_credentials()?;
    let mut credentials = read_credentials()?.ok_or("not logged in; run si login")?;
    let value = change(&mut credentials)?;
    write_credentials(&credentials)?;
    Ok(value)
}

#[derive(Clone, Serialize, Deserialize)]
struct KeyToken {
    token: String,
    expires_at: i64,
}

impl KeyToken {
    fn valid(&self, now: i64) -> bool {
        self.expires_at.saturating_sub(now) > REFRESH_MARGIN_SECONDS
    }

    fn fresh(access_token: String, expires_in: u64) -> Self {
        Self {
            token: access_token,
            expires_at: now_seconds().saturating_add(i64::try_from(expires_in).unwrap_or(i64::MAX)),
        }
    }
}

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
struct KeyTokenEntry {
    #[serde(skip_serializing_if = "Option::is_none")]
    discovery: Option<Discovery>,
    #[serde(skip_serializing_if = "Option::is_none")]
    access: Option<KeyToken>,
    resources: BTreeMap<String, KeyToken>,
}

fn key_tokens_path() -> Result<PathBuf> {
    Ok(config_directory()?.join("key-tokens.json"))
}

fn read_key_tokens_file() -> Result<BTreeMap<String, KeyTokenEntry>> {
    let path = key_tokens_path()?;
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(BTreeMap::new()),
        Err(error) => return Err(error.into()),
    };
    serde_json::from_str(&text).map_err(|error| {
        format!(
            "key token cache {} is not valid JSON ({error}); remove it",
            path.display()
        )
        .into()
    })
}

fn update_key_tokens<T>(
    cache_key: &str,
    change: impl FnOnce(&mut KeyTokenEntry) -> Result<T>,
) -> Result<T> {
    let _lock = lock_credentials()?;
    let mut entries = read_key_tokens_file()?;
    let entry = entries.entry(cache_key.to_owned()).or_default();
    let value = change(entry)?;
    write_private_json(&key_tokens_path()?, &entries)?;
    Ok(value)
}

fn key_cache_key(client_id: &str) -> String {
    let digest = Sha256::digest(client_id.as_bytes());
    let mut hex = String::with_capacity(digest.len() * 2);
    for byte in digest {
        for nibble in [byte >> 4, byte & 0x0f] {
            hex.push(char::from_digit(u32::from(nibble), 16).unwrap_or('0'));
        }
    }
    hex
}

#[derive(Debug, Deserialize)]
struct ProtectedResourceDocument {
    resource: String,
    authorization_servers: Vec<String>,
}

#[derive(Debug, Deserialize)]
struct AuthorizationServerMetadata {
    #[serde(default)]
    issuer: Option<String>,
    token_endpoint: String,
    #[serde(default)]
    revocation_endpoint: Option<String>,
    #[serde(default)]
    device_authorization_endpoint: Option<String>,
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

pub(super) fn discover(client: &Client, api_base: &str) -> Result<Discovery> {
    let protected_url = format!("{api_base}/.well-known/oauth-protected-resource");
    let protected: ProtectedResourceDocument = get_metadata(
        client,
        &protected_url,
        "the protected-resource metadata of the API",
    )?;
    let issuer = protected
        .authorization_servers
        .first()
        .map(String::as_str)
        .filter(|issuer| !issuer.is_empty())
        .ok_or("the protected-resource metadata of the API names no authorization server; check SI_API_URL")?
        .trim_end_matches('/')
        .to_owned();
    let metadata_url = format!("{issuer}/.well-known/oauth-authorization-server");
    let metadata: AuthorizationServerMetadata = get_metadata(
        client,
        &metadata_url,
        "the metadata of the authorization server",
    )?;
    let issuer = metadata
        .issuer
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| issuer.clone())
        .trim_end_matches('/')
        .to_owned();
    let token_endpoint = metadata.token_endpoint.trim_end_matches('/').to_owned();
    let revocation_endpoint = Some(
        metadata
            .revocation_endpoint
            .unwrap_or_else(|| format!("{issuer}/oauth2/revoke")),
    );
    let device_authorization_endpoint = metadata
        .device_authorization_endpoint
        .unwrap_or_else(|| format!("{issuer}/device/code"));
    Ok(Discovery {
        resource: protected.resource,
        issuer,
        token_endpoint,
        revocation_endpoint,
        device_authorization_endpoint,
    })
}

fn get_metadata<T: serde::de::DeserializeOwned>(
    client: &Client,
    url: &str,
    what: &str,
) -> Result<T> {
    let started = timing::started();
    let result = (|| -> Result<T> {
        let response = client
            .get(url)
            .header("accept", "application/json")
            .send()?;
        let status = response.status();
        let body = response.text()?;
        if !status.is_success() {
            return Err(format!(
                "cannot read {what} from {url}: HTTP {}; check SI_API_URL",
                status.as_u16()
            )
            .into());
        }
        serde_json::from_str(&body).map_err(|_| {
            format!("cannot read {what} from {url}: the answer is not JSON; check SI_API_URL")
                .into()
        })
    })();
    if let Some(started) = started {
        let host = url::Url::parse(url)
            .ok()
            .and_then(|url| url.host_str().map(str::to_owned));
        timing::emit("discovery", host.as_deref(), started, json!({}));
    }
    result
}

#[derive(Debug, Deserialize)]
pub(super) struct DeviceCodeResponse {
    pub(super) device_code: String,
    pub(super) user_code: String,
    pub(super) verification_uri_complete: String,
    pub(super) expires_in: u64,
    #[serde(default = "default_interval")]
    pub(super) interval: u64,
}

/// A token endpoint answer: the tokens on success or the OAuth error fields on a refusal.
pub(super) struct TokenFailure {
    pub(super) status: StatusCode,
    pub(super) error: Option<String>,
    pub(super) description: Option<String>,
}

impl TokenFailure {
    pub(super) fn code(&self) -> Option<&str> {
        self.error.as_deref()
    }

    pub(super) fn describe(&self) -> String {
        match (&self.error, &self.description) {
            (Some(error), Some(description)) if !description.is_empty() => {
                format!("{error}: {description}")
            }
            (Some(error), _) => error.clone(),
            (None, Some(description)) if !description.is_empty() => description.clone(),
            (None, _) => format!("HTTP {}", self.status.as_u16()),
        }
    }
}

#[derive(Deserialize)]
struct TokenResponseRaw {
    access_token: String,
    #[serde(default)]
    expires_in: Option<u64>,
    #[serde(default)]
    refresh_token: Option<String>,
}

pub(super) struct TokenResponse {
    pub(super) access_token: String,
    pub(super) expires_in: u64,
    pub(super) refresh_token: Option<String>,
}

#[derive(Deserialize)]
struct OAuthErrorBody {
    #[serde(default)]
    error: Option<String>,
    #[serde(default)]
    error_description: Option<String>,
}

fn parse_token_response(
    response: Response,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let status = response.status();
    let body = response.text()?;
    if status.is_success() {
        let raw: TokenResponseRaw = serde_json::from_str(&body).map_err(|_| {
            format!(
                "the authorization server answered HTTP {} without OAuth tokens; run si login",
                status.as_u16()
            )
        })?;
        return Ok(Ok(TokenResponse {
            access_token: raw.access_token,
            expires_in: raw.expires_in.unwrap_or(DEFAULT_EXPIRES_IN),
            refresh_token: raw.refresh_token,
        }));
    }
    let parsed = serde_json::from_str::<OAuthErrorBody>(&body).unwrap_or_else(|_| OAuthErrorBody {
        error: None,
        error_description: (!body.trim().is_empty())
            .then(|| body.trim().chars().take(200).collect()),
    });
    Ok(Err(TokenFailure {
        status,
        error: parsed.error,
        description: parsed.error_description,
    }))
}

fn post_form(
    client: &Client,
    url: &str,
    fields: &[(&str, &str)],
    headers: &[(&str, String)],
) -> Result<Response> {
    let mut serializer = url::form_urlencoded::Serializer::new(String::new());
    for (name, value) in fields {
        serializer.append_pair(name, value);
    }
    let mut request = client
        .post(url)
        .header("content-type", "application/x-www-form-urlencoded")
        .header("accept", "application/json")
        .body(serializer.finish());
    for (name, value) in headers {
        request = request.header(name, value.as_str());
    }
    Ok(request.send()?)
}

pub(super) fn request_device_code(
    client: &Client,
    discovery: &Discovery,
) -> Result<DeviceCodeResponse> {
    let response = post_form(
        client,
        &discovery.device_authorization_endpoint,
        &[
            ("client_id", "si"),
            ("scope", LOGIN_SCOPE),
            ("resource", &discovery.resource),
        ],
        &[],
    )?;
    let status = response.status();
    let body = response.text()?;
    if !status.is_success() {
        let failure = parse_failure(status, &body);
        return Err(crate::failure(
            format!(
                "the login could not start ({}); check SI_API_URL and run si login",
                failure.describe()
            ),
            1,
            None,
        ));
    }
    serde_json::from_str::<DeviceCodeResponse>(&body).map_err(|_| {
        format!(
            "the authorization server answered HTTP {} without a device code; run si login",
            status.as_u16()
        )
        .into()
    })
}

fn parse_failure(status: StatusCode, body: &str) -> TokenFailure {
    let parsed = serde_json::from_str::<OAuthErrorBody>(body).unwrap_or_else(|_| OAuthErrorBody {
        error: None,
        error_description: (!body.trim().is_empty())
            .then(|| body.trim().chars().take(200).collect()),
    });
    TokenFailure {
        status,
        error: parsed.error,
        description: parsed.error_description,
    }
}

pub(super) enum PollResponse {
    Approved(TokenResponse),
    Pending,
    SlowDown,
    Denied,
    Expired,
    Failed(TokenFailure),
}

pub(super) fn poll_device_token(
    client: &Client,
    token_endpoint: &str,
    device_code: &str,
) -> Result<PollResponse> {
    let started = timing::started();
    let result = (|| -> Result<PollResponse> {
        let response = post_form(
            client,
            token_endpoint,
            &[
                ("grant_type", DEVICE_GRANT_TYPE),
                ("device_code", device_code),
                ("client_id", "si"),
            ],
            &[],
        )?;
        match parse_token_response(response)? {
            Ok(tokens) => Ok(PollResponse::Approved(tokens)),
            Err(failure) => Ok(match failure.code() {
                Some("authorization_pending") => PollResponse::Pending,
                Some("slow_down") => PollResponse::SlowDown,
                Some("access_denied") => PollResponse::Denied,
                Some("expired_token") => PollResponse::Expired,
                _ => PollResponse::Failed(failure),
            }),
        }
    })();
    if let Some(started) = started {
        timing::emit("token", None, started, json!({ "grant": "exchange" }));
    }
    result
}

pub(super) fn refresh_login_token(
    client: &Client,
    token_endpoint: &str,
    refresh_token: &str,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let started = timing::started();
    let result = post_form(
        client,
        token_endpoint,
        &[
            ("grant_type", "refresh_token"),
            ("refresh_token", refresh_token),
            ("client_id", "si"),
        ],
        &[],
    )
    .and_then(parse_token_response);
    if let Some(started) = started {
        timing::emit("token", None, started, json!({ "grant": "refresh" }));
    }
    result
}

pub(super) fn exchange_login_token(
    client: &Client,
    token_endpoint: &str,
    subject_token: &str,
    resource: &str,
    authorization_details: Option<&str>,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let mut fields = vec![
        ("grant_type", TOKEN_EXCHANGE_GRANT_TYPE),
        ("client_id", "si"),
        ("subject_token", subject_token),
        ("subject_token_type", ACCESS_TOKEN_TYPE),
        ("resource", resource),
    ];
    if let Some(details) = authorization_details {
        fields.push(("authorization_details", details));
    }
    let started = timing::started();
    let result = post_form(client, token_endpoint, &fields, &[]).and_then(parse_token_response);
    if let Some(started) = started {
        timing::emit("token", None, started, json!({ "grant": "exchange" }));
    }
    result
}

fn basic_authorization(client_id: &str, secret: &str) -> String {
    format!(
        "Basic {}",
        Base64::encode_string(format!("{client_id}:{secret}").as_bytes())
    )
}

pub(super) fn client_credentials_token(
    client: &Client,
    token_endpoint: &str,
    client_id: &str,
    secret: &str,
    resource: &str,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let started = timing::started();
    let result = post_form(
        client,
        token_endpoint,
        &[("grant_type", "client_credentials"), ("resource", resource)],
        &[("authorization", basic_authorization(client_id, secret))],
    )
    .and_then(parse_token_response);
    if let Some(started) = started {
        timing::emit(
            "token",
            None,
            started,
            json!({ "grant": "client_credentials" }),
        );
    }
    result
}

pub(super) fn exchange_api_key_token(
    client: &Client,
    token_endpoint: &str,
    client_id: &str,
    secret: &str,
    subject_token: &str,
    resource: &str,
    authorization_details: Option<&str>,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let mut fields = vec![
        ("grant_type", TOKEN_EXCHANGE_GRANT_TYPE),
        ("subject_token", subject_token),
        ("subject_token_type", ACCESS_TOKEN_TYPE),
        ("resource", resource),
    ];
    if let Some(details) = authorization_details {
        fields.push(("authorization_details", details));
    }
    let started = timing::started();
    let result = post_form(
        client,
        token_endpoint,
        &fields,
        &[("authorization", basic_authorization(client_id, secret))],
    )
    .and_then(parse_token_response);
    if let Some(started) = started {
        timing::emit("token", None, started, json!({ "grant": "exchange" }));
    }
    result
}

pub(super) fn workload_token(
    client: &Client,
    token_endpoint: &str,
    assertion: &str,
    resource: &str,
) -> Result<std::result::Result<TokenResponse, TokenFailure>> {
    let started = timing::started();
    let result = post_form(
        client,
        token_endpoint,
        &[
            ("grant_type", JWT_BEARER_GRANT_TYPE),
            ("client_id", "svm"),
            ("assertion", assertion),
            ("resource", resource),
        ],
        &[],
    )
    .and_then(parse_token_response);
    if let Some(started) = started {
        timing::emit("token", None, started, json!({ "grant": "exchange" }));
    }
    result
}

/// Revokes one refresh token at the RFC 7009 endpoint with `client_id=si`. Returns the HTTP refusal reason when the server did not
/// answer 2xx.
pub(super) fn revoke_token(client: &Client, revocation_endpoint: &str, token: &str) -> Result<()> {
    let response = post_form(
        client,
        revocation_endpoint,
        &[
            ("token", token),
            ("token_type_hint", "refresh_token"),
            ("client_id", "si"),
        ],
        &[],
    )?;
    let status = response.status();
    let body = response.text()?;
    if status.is_success() {
        return Ok(());
    }
    let failure = parse_failure(status, &body);
    Err(failure.describe().into())
}

/// Calls `GET /whoami` with a fresh login token, before the login is saved.
pub(super) fn fetch_identity(client: &Client, api_base: &str, access_token: &str) -> Result<Value> {
    let response = client
        .get(format!("{api_base}/whoami"))
        .header("accept", "application/json")
        .header("authorization", format!("Bearer {access_token}"))
        .send()?;
    if response.status() == StatusCode::UNAUTHORIZED {
        return Err(expired_login_error());
    }
    crate::auth::checked(response, "run si login")?.body_json()
}

pub(super) struct AuthHeaders {
    pub(super) authorization: String,
    pub(super) login: bool,
    cached: Option<CachedAuthorization>,
}

#[derive(Clone)]
enum CachedAuthorization {
    ApiKeyAccess,
    ApiKeyResource(String),
}

impl AuthHeaders {
    pub(super) fn apply(&self, builder: RequestBuilder) -> RequestBuilder {
        builder.header("authorization", self.authorization.as_str())
    }

    pub(super) fn invalidate(&self) -> Result<bool> {
        let Some(cached) = &self.cached else {
            return Ok(false);
        };
        with_session(|session| match (&mut session.source, cached) {
            (Source::ApiKey(state), CachedAuthorization::ApiKeyAccess) => {
                state.invalidate(None)?;
                Ok(true)
            }
            (Source::ApiKey(state), CachedAuthorization::ApiKeyResource(resource)) => {
                state.invalidate(Some(resource))?;
                Ok(true)
            }
            _ => Ok(false),
        })
    }
}

pub(super) fn is_invalid_token(status: StatusCode, headers: &reqwest::header::HeaderMap) -> bool {
    status == StatusCode::UNAUTHORIZED
        && headers
            .get(reqwest::header::WWW_AUTHENTICATE)
            .and_then(|value| value.to_str().ok())
            .is_some_and(|value| value.to_ascii_lowercase().contains("invalid_token"))
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum AuthKind {
    Login,
    ApiKey,
    Workload,
}

struct CachedToken {
    access_token: String,
    expires_at: Timestamp,
}

impl CachedToken {
    fn valid(&self, now: i64) -> bool {
        self.expires_at.unix().saturating_sub(now) > REFRESH_MARGIN_SECONDS
    }

    fn fresh(access_token: String, expires_in: u64) -> Self {
        Self {
            access_token,
            expires_at: Timestamp::after_seconds(expires_in),
        }
    }
}

struct ApiKeyState {
    client_id: String,
    secret: String,
    cache_key: String,
    discovery: Option<Discovery>,
    access: Option<KeyToken>,
    resources: BTreeMap<String, KeyToken>,
}

struct WorkloadState {
    discovery: Option<Discovery>,
    assertion: Option<String>,
    tokens: BTreeMap<String, CachedToken>,
}

enum Source {
    Login { credentials: Box<Credentials> },
    ApiKey(ApiKeyState),
    Workload(WorkloadState),
}

impl Source {
    fn resolve() -> Result<Self> {
        let environment = environment()?;
        if let Some(key) = environment
            .si_api_key
            .as_deref()
            .filter(|value| !value.is_empty())
        {
            return ApiKeyState::parse(key).map(Self::ApiKey);
        }
        if credentials_path()?.exists() {
            let credentials =
                read_credentials()?.ok_or("the credentials file disappeared; run si login")?;
            return Ok(Self::Login {
                credentials: Box::new(credentials),
            });
        }
        let identity = identity_program_path()?;
        if identity.exists() {
            return Ok(Self::Workload(WorkloadState {
                discovery: None,
                assertion: None,
                tokens: BTreeMap::new(),
            }));
        }
        Err("not logged in; run si login".into())
    }
}

impl ApiKeyState {
    fn parse(key: &str) -> Result<Self> {
        if let Some(rest) = key.strip_prefix("si_")
            && !rest.contains('.')
        {
            return Err(crate::failure(
                "SI_API_KEY holds an old key; create a new key in the console",
                3,
                None,
            ));
        }
        let Some((client_id, secret)) = key
            .strip_prefix("si_")
            .and_then(|rest| rest.split_once('.'))
            .filter(|(client_id, secret)| !client_id.is_empty() && !secret.is_empty())
        else {
            return Err(crate::failure(
                "SI_API_KEY is not an API key of this version; create a new key in the console",
                3,
                None,
            ));
        };
        let cache_key = key_cache_key(client_id);
        let mut entries = read_key_tokens_file()?;
        let entry = entries.remove(&cache_key).unwrap_or_default();
        Ok(Self {
            client_id: client_id.to_owned(),
            secret: secret.to_owned(),
            cache_key,
            discovery: entry.discovery,
            access: entry.access,
            resources: entry.resources,
        })
    }

    fn discovery(&mut self, client: &Client) -> Result<Discovery> {
        if let Some(discovery) = &self.discovery {
            return Ok(discovery.clone());
        }
        let base = crate::client::api_base()?;
        let cache_key = self.cache_key.clone();
        let discovery = update_key_tokens(&cache_key, |entry| {
            if let Some(discovery) = &entry.discovery {
                return Ok(discovery.clone());
            }
            let discovery = discover(client, &base)?;
            entry.discovery = Some(discovery.clone());
            Ok(discovery)
        })?;
        self.discovery = Some(discovery.clone());
        Ok(discovery)
    }

    fn access(&mut self, client: &Client, now: i64) -> Result<(Discovery, String)> {
        if let (Some(discovery), Some(access)) = (&self.discovery, &self.access)
            && access.valid(now)
        {
            timing::cached_token();
            return Ok((discovery.clone(), access.token.clone()));
        }
        let base = crate::client::api_base()?;
        let client_id = self.client_id.clone();
        let secret = self.secret.clone();
        let cache_key = self.cache_key.clone();
        let (entry, served) = update_key_tokens(&cache_key, |entry| {
            if entry.discovery.is_some()
                && let Some(access) = &entry.access
                && access.valid(now)
            {
                return Ok((entry.clone(), true));
            }
            let discovery = discover(client, &base)?;
            let answer = client_credentials_token(
                client,
                &discovery.token_endpoint,
                &client_id,
                &secret,
                &discovery.resource,
            )?;
            let tokens = answer.map_err(|failure| {
                crate::failure(
                    format!(
                        "SI_API_KEY was refused ({}); create a new key in the console",
                        failure.describe()
                    ),
                    3,
                    None,
                )
            })?;
            entry.discovery = Some(discovery);
            entry.access = Some(KeyToken::fresh(tokens.access_token, tokens.expires_in));
            Ok((entry.clone(), false))
        })?;
        if served {
            timing::cached_token();
        }
        self.discovery = entry.discovery;
        self.access = entry.access;
        self.resources = entry.resources;
        match (self.discovery.as_ref(), self.access.as_ref()) {
            (Some(discovery), Some(access)) => Ok((discovery.clone(), access.token.clone())),
            _ => Err("the API key token cache is missing a token; retry the command".into()),
        }
    }

    fn token(&mut self, client: &Client, resource: Option<&str>) -> Result<String> {
        let now = now_seconds();
        let (discovery, api) = self.access(client, now)?;
        let Some(resource) = resource else {
            return Ok(api);
        };
        if let Some(cached) = self.resources.get(resource)
            && cached.valid(now)
        {
            timing::cached_token();
            return Ok(cached.token.clone());
        }
        let resource = resource.to_owned();
        let client_id = self.client_id.clone();
        let secret = self.secret.clone();
        let cache_key = self.cache_key.clone();
        let (entry, served) = update_key_tokens(&cache_key, |entry| {
            if let Some(cached) = entry.resources.get(&resource)
                && cached.valid(now)
            {
                return Ok((entry.clone(), true));
            }
            let answer = exchange_api_key_token(
                client,
                &discovery.token_endpoint,
                &client_id,
                &secret,
                &api,
                &resource,
                None,
            )?;
            let tokens = answer.map_err(|failure| {
                crate::failure(
                    format!(
                        "the authorization server refused the SVM token exchange ({}); run si login or check the key",
                        failure.describe()
                    ),
                    3,
                    None,
                )
            })?;
            entry.resources.insert(
                resource.clone(),
                KeyToken::fresh(tokens.access_token, tokens.expires_in),
            );
            Ok((entry.clone(), false))
        })?;
        if served {
            timing::cached_token();
        }
        self.discovery = entry.discovery;
        self.access = entry.access;
        self.resources = entry.resources;
        self.resources
            .get(&resource)
            .map(|cached| cached.token.clone())
            .ok_or_else(|| {
                "the API key token cache is missing the SVM token; retry the command".into()
            })
    }

    fn invalidate(&mut self, resource: Option<&str>) -> Result<()> {
        let cache_key = self.cache_key.clone();
        if let Some(resource) = resource {
            self.resources.remove(resource);
            let resource = resource.to_owned();
            update_key_tokens(&cache_key, |entry| {
                entry.resources.remove(&resource);
                Ok(())
            })?;
        } else {
            self.access = None;
            update_key_tokens(&cache_key, |entry| {
                entry.access = None;
                Ok(())
            })?;
        }
        Ok(())
    }

    fn grant_token(
        &mut self,
        client: &Client,
        resource: &str,
        authorization_details: &str,
    ) -> Result<TokenResponse> {
        let now = now_seconds();
        let (discovery, api) = self.access(client, now)?;
        let answer = exchange_api_key_token(
            client,
            &discovery.token_endpoint,
            &self.client_id,
            &self.secret,
            &api,
            resource,
            Some(authorization_details),
        )?;
        answer.map_err(|failure| {
            crate::failure(
                format!(
                    "the authorization server refused the SVM grant ({}); check the key",
                    failure.describe()
                ),
                3,
                None,
            )
        })
    }
}

impl WorkloadState {
    fn discovery(&mut self, client: &Client) -> Result<Discovery> {
        if self.discovery.is_none() {
            let base = crate::client::api_base()?;
            self.discovery = Some(discover(client, &base)?);
        }
        self.discovery
            .clone()
            .ok_or_else(|| "the authorization server discovery is missing; check SI_API_URL".into())
    }

    fn token(&mut self, client: &Client, resource: Option<&str>) -> Result<String> {
        let discovery = self.discovery(client)?;
        let resource = resource.unwrap_or(&discovery.resource).to_owned();
        let now = now_seconds();
        if let Some(cached) = self.tokens.get(&resource)
            && cached.valid(now)
        {
            timing::cached_token();
            return Ok(cached.access_token.clone());
        }
        let assertion = if let Some(assertion) = &self.assertion {
            assertion.clone()
        } else {
            let identity = identity_program_path()?;
            let audience = format!("{}/oauth2/token", discovery.issuer);
            let assertion = run_identity_program(&identity, &audience)?;
            self.assertion = Some(assertion.clone());
            assertion
        };
        let answer = workload_token(client, &discovery.token_endpoint, &assertion, &resource)?;
        let tokens = answer.map_err(|failure| {
            crate::failure(
                format!(
                    "the authorization server refused the SVM workload token ({}); run si login or set SI_API_KEY",
                    failure.describe()
                ),
                3,
                None,
            )
        })?;
        let cached = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        let token = cached.access_token.clone();
        self.tokens.insert(resource, cached);
        Ok(token)
    }
}

fn identity_program_path() -> Result<PathBuf> {
    if cfg!(debug_assertions)
        && let Some(path) = &environment()?.si_test_svm_identity_path
    {
        return Ok(path.clone());
    }
    Ok(PathBuf::from(SVM_IDENTITY_PATH))
}

fn run_identity_program(path: &Path, audience: &str) -> Result<String> {
    let output = std::process::Command::new(path)
        .arg("--audience")
        .arg(audience)
        .output()
        .map_err(|error| {
            format!(
                "cannot run the SVM identity program {}: {error}; run si login or set SI_API_KEY",
                path.display()
            )
        })?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let detail = stderr.trim();
        return Err(format!(
            "the SVM identity program {} failed{}; run si login or set SI_API_KEY",
            path.display(),
            if detail.is_empty() {
                String::new()
            } else {
                format!(": {detail}")
            }
        )
        .into());
    }
    let token = String::from_utf8(output.stdout)
        .map_err(|_| "the SVM identity program printed a token that is not UTF-8")?
        .trim()
        .to_owned();
    if token.is_empty() {
        return Err(format!(
            "the SVM identity program {} printed no token; check the SVM identity setup or run si login",
            path.display()
        )
        .into());
    }
    Ok(token)
}

struct LoginState<'a> {
    credentials: &'a mut Credentials,
}

impl LoginState<'_> {
    fn api_token(&mut self, client: &Client, now: i64) -> Result<String> {
        let still_valid = self
            .credentials
            .access_token
            .as_ref()
            .zip(self.credentials.access_expires_at.as_ref())
            .is_some_and(|(_token, expires)| {
                expires.unix().saturating_sub(now) > REFRESH_MARGIN_SECONDS
            });
        if still_valid && let Some(token) = &self.credentials.access_token {
            timing::cached_token();
            return Ok(token.clone());
        }
        let (access_token, access_expires_at, refresh_token) = update_credentials(|credentials| {
            let fresh_valid = credentials
                .access_token
                .as_ref()
                .zip(credentials.access_expires_at.as_ref())
                .is_some_and(|(_token, expires)| {
                    expires.unix().saturating_sub(now) > REFRESH_MARGIN_SECONDS
                });
            if fresh_valid {
                timing::cached_token();
            } else {
                let Some(refresh_token) = credentials.refresh_token.clone() else {
                    let has_tokens = credentials.access_token.is_some();
                    return Err(if has_tokens {
                        expired_login_error()
                    } else {
                        "not logged in; run si login".into()
                    });
                };
                let token_endpoint = credentials
                    .token_endpoint
                    .clone()
                    .ok_or("the credentials file has no token endpoint; run si login")?;
                let answer = refresh_login_token(client, &token_endpoint, &refresh_token)?;
                let tokens = match answer {
                    Ok(tokens) => tokens,
                    Err(failure) => {
                        return Err(if failure.code() == Some("invalid_grant") {
                            expired_login_error()
                        } else {
                            crate::failure(
                                format!(
                                    "the authorization server refused to refresh the login ({}); run si login",
                                    failure.describe()
                                ),
                                3,
                                None,
                            )
                        });
                    }
                };
                let refresh_token = tokens.refresh_token.clone().unwrap_or(refresh_token);
                let access_expires_at = Timestamp::after_seconds(tokens.expires_in);
                credentials.access_token = Some(tokens.access_token);
                credentials.access_expires_at = Some(access_expires_at);
                credentials.refresh_token = Some(refresh_token);
            }
            let access_token = credentials
                .access_token
                .clone()
                .ok_or("not logged in; run si login")?;
            Ok((
                access_token,
                credentials.access_expires_at.clone(),
                credentials.refresh_token.clone(),
            ))
        })?;
        self.credentials.access_token = Some(access_token.clone());
        self.credentials.access_expires_at = access_expires_at;
        self.credentials.refresh_token = refresh_token;
        Ok(access_token)
    }

    fn resource_token(&mut self, client: &Client, resource: &str, now: i64) -> Result<String> {
        if let Some(cached) = self.credentials.svm_tokens.get(resource)
            && cached.expires_at.unix().saturating_sub(now) > REFRESH_MARGIN_SECONDS
        {
            timing::cached_token();
            return Ok(cached.access_token.clone());
        }
        let api = self.api_token(client, now)?;
        let token_endpoint = self
            .credentials
            .token_endpoint
            .clone()
            .ok_or("the credentials file has no token endpoint; run si login")?;
        let answer = exchange_login_token(client, &token_endpoint, &api, resource, None)?;
        let tokens = match answer {
            Ok(tokens) => tokens,
            Err(failure) => {
                return Err(if failure.code() == Some("invalid_grant") {
                    expired_login_error()
                } else {
                    crate::failure(
                        format!(
                            "the authorization server refused the SVM token exchange ({}); run si login",
                            failure.describe()
                        ),
                        3,
                        None,
                    )
                });
            }
        };
        let token = ResourceToken {
            access_token: tokens.access_token,
            expires_at: Timestamp::after_seconds(tokens.expires_in),
        };
        let access_token = token.access_token.clone();
        self.credentials
            .svm_tokens
            .insert(resource.to_owned(), token.clone());
        update_credentials(|credentials| {
            credentials.svm_tokens.insert(resource.to_owned(), token);
            Ok(())
        })?;
        Ok(access_token)
    }
}

struct Session {
    source: Source,
}

static SESSION: OnceLock<Mutex<Option<Session>>> = OnceLock::new();

fn with_session<T>(run: impl FnOnce(&mut Session) -> Result<T>) -> Result<T> {
    let lock = SESSION.get_or_init(|| Mutex::new(None));
    let mut guard = lock
        .lock()
        .map_err(|_| "the credential state is unavailable; retry the command")?;
    if guard.is_none() {
        *guard = Some(Session {
            source: Source::resolve()?,
        });
    }
    match guard.as_mut() {
        Some(session) => run(session),
        None => Err("not logged in; run si login".into()),
    }
}

pub(super) fn kind() -> Result<AuthKind> {
    with_session(|session| {
        Ok(match &session.source {
            Source::Login { .. } => AuthKind::Login,
            Source::ApiKey(_) => AuthKind::ApiKey,
            Source::Workload(_) => AuthKind::Workload,
        })
    })
}

/// Exchanges the current credential's API token for one SVM host resource, narrowed by RFC 9396 `authorization_details`.
pub(super) fn grant_token(
    client: &Client,
    resource: &str,
    authorization_details: &str,
) -> Result<TokenResponse> {
    with_session(|session| match &mut session.source {
        Source::Login { credentials } => {
            let now = now_seconds();
            let api = LoginState {
                credentials: credentials.as_mut(),
            }
            .api_token(client, now)?;
            let token_endpoint = credentials
                .token_endpoint
                .clone()
                .ok_or("the credentials file has no token endpoint; run si login")?;
            let answer = exchange_login_token(
                client,
                &token_endpoint,
                &api,
                resource,
                Some(authorization_details),
            )?;
            answer.map_err(|failure| {
                if failure.code() == Some("invalid_grant") {
                    expired_login_error()
                } else {
                    crate::failure(
                        format!(
                            "the authorization server refused the SVM grant ({}); run si login",
                            failure.describe()
                        ),
                        3,
                        None,
                    )
                }
            })
        }
        Source::ApiKey(state) => state.grant_token(client, resource, authorization_details),
        Source::Workload(_) => Err(crate::failure(
            "A grant needs an API key: an SVM's own identity cannot narrow a token. Set SI_API_KEY.",
            3,
            Some("grant_needs_api_key"),
        )),
    })
}

/// Revokes one grant's exchanged access token at the authorization server (RFC 7009) with the current credential.
pub(super) fn revoke_grant(client: &Client, token: &str) -> Result<()> {
    with_session(|session| match &mut session.source {
        Source::Login { credentials } => {
            let endpoint = if let Some(endpoint) = credentials.revocation_endpoint.clone() {
                endpoint
            } else {
                let base = crate::client::api_base()?;
                discover(client, &base)?
                    .revocation_endpoint
                    .unwrap_or_else(|| format!("{}/oauth2/revoke", base.trim_end_matches('/')))
            };
            let response = post_form(
                client,
                &endpoint,
                &[
                    ("token", token),
                    ("token_type_hint", "access_token"),
                    ("client_id", "si"),
                ],
                &[],
            )?;
            grant_revoke_response(response)
        }
        Source::ApiKey(state) => {
            let discovery = state.discovery(client)?;
            let endpoint = discovery
                .revocation_endpoint
                .ok_or("the authorization server publishes no revocation endpoint")?;
            let authorization = basic_authorization(&state.client_id, &state.secret);
            let response = post_form(
                client,
                &endpoint,
                &[("token", token), ("token_type_hint", "access_token")],
                &[("authorization", authorization)],
            )?;
            grant_revoke_response(response)
        }
        Source::Workload(_) => Err(crate::failure(
            "A grant needs an API key: an SVM's own identity cannot narrow a token. Set SI_API_KEY.",
            3,
            Some("grant_needs_api_key"),
        )),
    })
}

fn grant_revoke_response(response: Response) -> Result<()> {
    let status = response.status();
    let body = response.text()?;
    if status.is_success() {
        return Ok(());
    }
    let failure = parse_failure(status, &body);
    Err(failure.describe().into())
}

pub(super) fn auth_headers(client: &Client, svm_resource: Option<&str>) -> Result<AuthHeaders> {
    with_session(|session| match &mut session.source {
        Source::Login { credentials } => {
            let now = now_seconds();
            let token = {
                let mut state = LoginState {
                    credentials: credentials.as_mut(),
                };
                match svm_resource {
                    Some(resource) => state.resource_token(client, resource, now)?,
                    None => state.api_token(client, now)?,
                }
            };
            Ok(AuthHeaders {
                authorization: format!("Bearer {token}"),
                login: true,
                cached: None,
            })
        }
        Source::ApiKey(state) => {
            let token = state.token(client, svm_resource)?;
            let cached = match svm_resource {
                Some(resource) => CachedAuthorization::ApiKeyResource(resource.to_owned()),
                None => CachedAuthorization::ApiKeyAccess,
            };
            Ok(AuthHeaders {
                authorization: format!("Bearer {token}"),
                login: false,
                cached: Some(cached),
            })
        }
        Source::Workload(state) => {
            let token = state.token(client, svm_resource)?;
            Ok(AuthHeaders {
                authorization: format!("Bearer {token}"),
                login: false,
                cached: None,
            })
        }
    })
}

/// Seconds since the Unix epoch.
pub(super) fn now_seconds() -> i64 {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |duration| duration.as_secs());
    i64::try_from(seconds).unwrap_or(i64::MAX)
}

pub(super) fn expired_login_error() -> Box<dyn std::error::Error> {
    crate::failure("not logged in: the login expired; run si login", 3, None)
}

/// A client for OAuth requests of the CLI: no redirects and the CLI's user agent.
pub(super) fn http_client(timeout: Duration) -> Result<Client> {
    Client::build(
        reqwest::blocking::Client::builder()
            .timeout(timeout)
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(crate::client::user_agent()),
        true,
    )
}
