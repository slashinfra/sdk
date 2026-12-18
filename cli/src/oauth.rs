//! OAuth 2.1 credentials of `si`: the login in credentials.json, the credential-keyed token cache, discovery, the
//! device/refresh/exchange/client-credentials/JWT-bearer wire calls, and the per-request `Authorization` header for logins,
//! API keys and SVM workload tokens.

use crate::{
    Result,
    auth::JsonBody,
    environment::environment,
    guest::SVM_IDENTITY_PATH,
    state::{self, CachedToken, Discovery, Entry},
    timing::{self, Client, RequestBuilder, Response},
};
use base64ct::{Base64, Encoding};
use reqwest::StatusCode;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    io,
    path::{Path, PathBuf},
    sync::{Mutex, OnceLock},
    time::Duration,
};

const DEVICE_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:device_code";
const TOKEN_EXCHANGE_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:token-exchange";
const JWT_BEARER_GRANT_TYPE: &str = "urn:ietf:params:oauth:grant-type:jwt-bearer";
const ACCESS_TOKEN_TYPE: &str = "urn:ietf:params:oauth:token-type:access_token";
const LOGIN_SCOPE: &str = "offline_access si:owner";
const DEFAULT_EXPIRES_IN: u64 = 900;

pub(super) use state::{Timestamp, now_seconds};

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

/// `~/.config/si/credentials.json` (or `$SI_CONFIG_DIR/credentials.json`): the OAuth login state. A login is bound to one API origin.
#[derive(Clone, Default, Serialize, Deserialize)]
pub(super) struct Credentials {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) issuer: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) token_endpoint: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) revocation_endpoint: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) api_url: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) login_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) refresh_token: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) email: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) org: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) role: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) pending: Option<Pending>,
}

pub(super) fn credentials_path() -> Result<PathBuf> {
    state::credentials_path()
}

fn read_credentials_at(path: &Path) -> Result<Option<Credentials>> {
    let text = match std::fs::read_to_string(path) {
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

pub(super) fn read_credentials() -> Result<Option<Credentials>> {
    let started = timing::started();
    let result = read_credentials_at(&credentials_path()?);
    if let Some(started) = started {
        timing::emit("config", None, started, json!({}));
    }
    result
}

/// Locks, reads, changes and atomically writes the credentials file; absent is an empty login state for the change.
pub(super) fn update_credentials<T>(
    change: impl FnOnce(&mut Option<Credentials>) -> Result<T>,
) -> Result<T> {
    state::update(&credentials_path()?, read_credentials_at, change)
}

pub(super) fn delete_credentials() -> Result<()> {
    state::delete(&credentials_path()?)
}

pub(super) fn new_login_id() -> Result<String> {
    let mut bytes = [0_u8; 16];
    getrandom::fill(&mut bytes)?;
    let mut id = String::with_capacity(32);
    for byte in bytes {
        use std::fmt::Write as _;
        write!(id, "{byte:02x}")?;
    }
    Ok(id)
}

pub(super) fn discover(client: &Client, api_base: &str) -> Result<Discovery> {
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

/// Revokes one refresh token at the RFC 7009 endpoint with `client_id=si`.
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

#[derive(Clone)]
enum TokenSlot {
    Api,
    Machines(String),
    Host(String),
}

#[derive(Clone)]
struct CachedAuthorization {
    api_base: String,
    credential: String,
    slot: TokenSlot,
}

pub(super) struct AuthHeaders {
    pub(super) authorization: String,
    pub(super) login: bool,
    cached: CachedAuthorization,
}

impl AuthHeaders {
    pub(super) fn apply(&self, builder: RequestBuilder) -> RequestBuilder {
        builder.header("authorization", self.authorization.as_str())
    }

    pub(super) fn invalidate(&self) -> Result<bool> {
        drop_token(
            &self.cached.api_base,
            &self.cached.credential,
            &self.cached.slot,
        )?;
        Ok(true)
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

struct LoginSource {
    credentials: Credentials,
    login_id: String,
    api_base: String,
}

struct ApiKeySource {
    client_id: String,
    secret: String,
    cache_key: String,
    api_base: String,
}

struct WorkloadSource {
    identity_path: PathBuf,
    credential: String,
    api_base: String,
}

enum Source {
    Login(Box<LoginSource>),
    ApiKey(ApiKeySource),
    Workload(WorkloadSource),
}

impl Source {
    fn resolve() -> Result<Self> {
        let environment = environment()?;
        let api_base = crate::client::api_base()?;
        if let Some(key) = environment
            .si_api_key
            .as_deref()
            .filter(|value| !value.is_empty())
        {
            let (client_id, secret) = parse_key(key)?;
            let cache_key = key_cache_key(&client_id);
            return Ok(Self::ApiKey(ApiKeySource {
                client_id,
                secret,
                cache_key,
                api_base,
            }));
        }
        if let Some(credentials) = read_credentials()?
            && let Some(login_id) = login_id_for(&credentials, &api_base)
        {
            return Ok(Self::Login(Box::new(LoginSource {
                credentials,
                login_id,
                api_base,
            })));
        }
        let identity_path = identity_program_path()?;
        if identity_path.exists() {
            let credential = workload_credential(&api_base)?;
            return Ok(Self::Workload(WorkloadSource {
                identity_path,
                credential,
                api_base,
            }));
        }
        Err(not_logged_in("Not logged in."))
    }

    fn api_base(&self) -> &str {
        match self {
            Self::Login(source) => &source.api_base,
            Self::ApiKey(source) => &source.api_base,
            Self::Workload(source) => &source.api_base,
        }
    }

    fn credential(&self) -> String {
        match self {
            Self::Login(source) => format!("login:{}", source.login_id),
            Self::ApiKey(source) => format!("key:{}", source.cache_key),
            Self::Workload(source) => source.credential.clone(),
        }
    }

    fn kind(&self) -> AuthKind {
        match self {
            Self::Login(_) => AuthKind::Login,
            Self::ApiKey(_) => AuthKind::ApiKey,
            Self::Workload(_) => AuthKind::Workload,
        }
    }

    fn token(&self, client: &Client, slot: &TokenSlot) -> Result<String> {
        let api_base = self.api_base().to_owned();
        let credential = self.credential();
        if matches!(slot, TokenSlot::Machines(_)) {
            let _lock = state::fetch_lock()?;
            if let Some(token) = cached_token(&api_base, &credential, slot)? {
                timing::cached_token();
                return Ok(token);
            }
            return match self {
                Self::Login(source) => source.token(client, slot),
                Self::ApiKey(source) => source.token(client, slot),
                Self::Workload(source) => source.token(client, slot),
            };
        }
        if let Self::ApiKey(source) = self
            && matches!(slot, TokenSlot::Host(_))
        {
            source.api_token(client, &credential)?;
        }
        if let Some(token) = cached_token(&api_base, &credential, slot)? {
            timing::cached_token();
            return Ok(token);
        }
        let token = match self {
            Self::Login(source) => source.token(client, slot)?,
            Self::ApiKey(source) => source.token(client, slot)?,
            Self::Workload(source) => source.token(client, slot)?,
        };
        Ok(token)
    }
}

fn machines_token_for_entry<'a>(entry: &'a Entry, resource: &str) -> Option<&'a CachedToken> {
    let token = entry.machines_token.as_ref()?;
    if let Some(saved) = &token.resource {
        return (saved == resource).then_some(token);
    }
    let template = entry.host_template.as_deref()?;
    let sample = format!("https://{}", template.replace("{id}", "x"));
    (machines_resource(&sample).as_deref() == Some(resource)).then_some(token)
}

fn token_in_entry<'a>(entry: Option<&'a Entry>, slot: &TokenSlot) -> Option<&'a CachedToken> {
    let entry = entry?;
    match slot {
        TokenSlot::Api => entry.api_token.as_ref(),
        TokenSlot::Machines(resource) => machines_token_for_entry(entry, resource),
        TokenSlot::Host(resource) => entry.svm_tokens.get(resource),
    }
}

fn cached_token(api_base: &str, credential: &str, slot: &TokenSlot) -> Result<Option<String>> {
    let entry = state::read_entry(api_base, credential)?;
    let now = now_seconds();
    Ok(token_in_entry(entry.as_ref(), slot)
        .filter(|token| token.valid(now))
        .map(|token| token.access_token.clone()))
}

fn store_token(
    api_base: &str,
    credential: &str,
    slot: &TokenSlot,
    token: CachedToken,
) -> Result<()> {
    state::update_entry(api_base, credential, |entry| {
        match slot {
            TokenSlot::Api => entry.api_token = Some(token),
            TokenSlot::Machines(_) => entry.machines_token = Some(token),
            TokenSlot::Host(resource) => {
                entry.svm_tokens.insert(resource.clone(), token);
            }
        }
        Ok(())
    })
}

fn drop_token(api_base: &str, credential: &str, slot: &TokenSlot) -> Result<()> {
    state::update_entry(api_base, credential, |entry| {
        match slot {
            TokenSlot::Api => entry.api_token = None,
            TokenSlot::Machines(_) => entry.machines_token = None,
            TokenSlot::Host(resource) => {
                entry.svm_tokens.remove(resource);
            }
        }
        Ok(())
    })
}

fn parse_key(key: &str) -> Result<(String, String)> {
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
    Ok((client_id.to_owned(), secret.to_owned()))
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

fn login_id_for(credentials: &Credentials, api_base: &str) -> Option<String> {
    if credentials.api_url.as_deref() != Some(api_base) {
        return None;
    }
    credentials
        .login_id
        .clone()
        .filter(|login_id| !login_id.is_empty())
}

fn workload_id() -> String {
    if let Ok(text) = std::fs::read_to_string("/etc/hostname") {
        let id = text.trim();
        if !id.is_empty() {
            return id.to_owned();
        }
    }
    "local".into()
}

fn workload_credential(api_base: &str) -> Result<String> {
    let candidate = format!("svm:{}", workload_id());
    if state::read_entry(api_base, &candidate)?.is_some() {
        return Ok(candidate);
    }
    let prefix = format!("{api_base}|svm:");
    let matching = state::load_cache()?
        .entries
        .keys()
        .filter_map(|key| key.strip_prefix(&prefix).map(str::to_owned))
        .collect::<Vec<_>>();
    if matching.len() == 1
        && let Some(credential) = matching.into_iter().next()
    {
        return Ok(credential);
    }
    Ok(candidate)
}

/// The cache credential of this process without making an auth request, or None when there is no credential.
pub(super) fn credential_for(api_base: &str) -> Result<Option<String>> {
    Ok(credential_source_for(api_base)?.map(|(credential, _)| credential))
}

/// Whether this process would authenticate as the SVM's workload identity.
pub(super) fn inside_svm(api_base: &str) -> Result<bool> {
    Ok(credential_source_for(api_base)?.is_some_and(|(_, workload)| workload))
}

fn credential_source_for(api_base: &str) -> Result<Option<(String, bool)>> {
    let environment = environment()?;
    if let Some(key) = environment
        .si_api_key
        .as_deref()
        .filter(|value| !value.is_empty())
    {
        let (client_id, _) = parse_key(key)?;
        return Ok(Some((format!("key:{}", key_cache_key(&client_id)), false)));
    }
    if let Some(credentials) = read_credentials()?
        && let Some(login_id) = login_id_for(&credentials, api_base)
    {
        return Ok(Some((format!("login:{login_id}"), false)));
    }
    let identity_path = identity_program_path()?;
    if identity_path.exists() {
        return Ok(Some((workload_credential(api_base)?, true)));
    }
    Ok(None)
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

fn discovery_for(client: &Client, api_base: &str, credential: &str) -> Result<Discovery> {
    if let Some(discovery) =
        state::read_entry(api_base, credential)?.and_then(|entry| entry.discovery)
    {
        return Ok(discovery);
    }
    let discovery = discover(client, api_base)?;
    let stored = discovery.clone();
    state::update_entry(api_base, credential, |entry| {
        entry.discovery = Some(stored);
        Ok(())
    })?;
    Ok(discovery)
}

impl ApiKeySource {
    fn token(&self, client: &Client, slot: &TokenSlot) -> Result<String> {
        let credential = format!("key:{}", self.cache_key);
        match slot {
            TokenSlot::Api => self.api_token(client, &credential),
            TokenSlot::Machines(resource) => self.machines_token(client, &credential, resource),
            TokenSlot::Host(resource) => self.host_token(client, &credential, resource),
        }
    }

    fn api_token(&self, client: &Client, credential: &str) -> Result<String> {
        if let Some(token) = cached_token(&self.api_base, credential, &TokenSlot::Api)? {
            timing::cached_token();
            return Ok(token);
        }
        let discovery = discovery_for(client, &self.api_base, credential)?;
        let answer = client_credentials_token(
            client,
            &discovery.token_endpoint,
            &self.client_id,
            &self.secret,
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
        let token = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        store_token(&self.api_base, credential, &TokenSlot::Api, token.clone())?;
        Ok(token.access_token)
    }

    fn host_token(&self, client: &Client, credential: &str, resource: &str) -> Result<String> {
        let api = self.api_token(client, credential)?;
        let discovery = discovery_for(client, &self.api_base, credential)?;
        let answer = exchange_api_key_token(
            client,
            &discovery.token_endpoint,
            &self.client_id,
            &self.secret,
            &api,
            resource,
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
        let token = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        store_token(
            &self.api_base,
            credential,
            &TokenSlot::Host(resource.to_owned()),
            token.clone(),
        )?;
        Ok(token.access_token)
    }

    fn machines_token(&self, client: &Client, credential: &str, resource: &str) -> Result<String> {
        let discovery = discovery_for(client, &self.api_base, credential)?;
        let answer = client_credentials_token(
            client,
            &discovery.token_endpoint,
            &self.client_id,
            &self.secret,
            resource,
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
        let token =
            CachedToken::fresh(tokens.access_token, tokens.expires_in).with_resource(resource);
        store_token(
            &self.api_base,
            credential,
            &TokenSlot::Machines(resource.to_owned()),
            token.clone(),
        )?;
        Ok(token.access_token)
    }

    fn grant_token(
        &self,
        client: &Client,
        resource: &str,
        authorization_details: &str,
    ) -> Result<TokenResponse> {
        let credential = format!("key:{}", self.cache_key);
        let api = self.api_token(client, &credential)?;
        let discovery = discovery_for(client, &self.api_base, &credential)?;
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

impl LoginSource {
    fn credential(&self) -> String {
        format!("login:{}", self.login_id)
    }

    fn token(&self, client: &Client, slot: &TokenSlot) -> Result<String> {
        let credential = self.credential();
        match slot {
            TokenSlot::Api => self.api_token(client, &credential),
            TokenSlot::Machines(resource) => self.machines_token(client, &credential, resource),
            TokenSlot::Host(resource) => self.host_token(client, &credential, resource),
        }
    }

    fn api_token(&self, client: &Client, credential: &str) -> Result<String> {
        if let Some(token) = cached_token(&self.api_base, credential, &TokenSlot::Api)? {
            timing::cached_token();
            return Ok(token);
        }
        let Some(credentials) = read_credentials()? else {
            return Err(not_logged_in("Not logged in."));
        };
        if login_id_for(&credentials, &self.api_base).as_deref() != Some(self.login_id.as_str()) {
            return Err(not_logged_in("Not logged in."));
        }
        let Some(refresh_token) = credentials.refresh_token.clone() else {
            return Err(
                if credentials.email.is_some() || credentials.pending.is_none() {
                    expired_login_error()
                } else {
                    not_logged_in("Not logged in.")
                },
            );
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
        let login_id = self.login_id.clone();
        let api_base = self.api_base.clone();
        let kept = update_credentials(|slot| {
            let Some(current) = slot.as_mut() else {
                return Ok(false);
            };
            if current.login_id.as_deref() != Some(login_id.as_str())
                || current.api_url.as_deref() != Some(api_base.as_str())
            {
                return Ok(false);
            }
            current.refresh_token = Some(refresh_token);
            Ok(true)
        })?;
        if !kept {
            return Err(not_logged_in("Not logged in."));
        }
        let token = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        store_token(&self.api_base, credential, &TokenSlot::Api, token.clone())?;
        Ok(token.access_token)
    }

    fn host_token(&self, client: &Client, credential: &str, resource: &str) -> Result<String> {
        let api = self.api_token(client, credential)?;
        let Some(credentials) = read_credentials()? else {
            return Err(not_logged_in("Not logged in."));
        };
        if login_id_for(&credentials, &self.api_base).as_deref() != Some(self.login_id.as_str()) {
            return Err(not_logged_in("Not logged in."));
        }
        let token_endpoint = credentials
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
        let token = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        store_token(
            &self.api_base,
            credential,
            &TokenSlot::Host(resource.to_owned()),
            token.clone(),
        )?;
        Ok(token.access_token)
    }
}

impl LoginSource {
    fn machines_token(&self, client: &Client, credential: &str, resource: &str) -> Result<String> {
        let api = self.api_token(client, credential)?;
        let Some(credentials) = read_credentials()? else {
            return Err(not_logged_in("Not logged in."));
        };
        if login_id_for(&credentials, &self.api_base).as_deref() != Some(self.login_id.as_str()) {
            return Err(not_logged_in("Not logged in."));
        }
        let token_endpoint = credentials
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
                            "the authorization server refused the machines token exchange ({}); run si login",
                            failure.describe()
                        ),
                        3,
                        None,
                    )
                });
            }
        };
        let token =
            CachedToken::fresh(tokens.access_token, tokens.expires_in).with_resource(resource);
        store_token(
            &self.api_base,
            credential,
            &TokenSlot::Machines(resource.to_owned()),
            token.clone(),
        )?;
        Ok(token.access_token)
    }
}

static ASSERTION: OnceLock<Mutex<Option<String>>> = OnceLock::new();

fn identity_assertion(path: &Path, audience: &str) -> Result<String> {
    let lock = ASSERTION.get_or_init(|| Mutex::new(None));
    if let Some(assertion) = lock
        .lock()
        .map_err(|_| "the workload identity state is unavailable; retry the command")?
        .as_ref()
    {
        return Ok(assertion.clone());
    }
    let assertion = run_identity_program(path, audience)?;
    *lock
        .lock()
        .map_err(|_| "the workload identity state is unavailable; retry the command")? =
        Some(assertion.clone());
    Ok(assertion)
}

impl WorkloadSource {
    fn token(&self, client: &Client, slot: &TokenSlot) -> Result<String> {
        let discovery = discovery_for(client, &self.api_base, &self.credential)?;
        let resource = match slot {
            TokenSlot::Api => discovery.resource.clone(),
            TokenSlot::Machines(resource) | TokenSlot::Host(resource) => resource.clone(),
        };
        let audience = format!("{}/oauth2/token", discovery.issuer);
        let assertion = identity_assertion(&self.identity_path, &audience)?;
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
        let stored_slot = match slot {
            TokenSlot::Api => TokenSlot::Api,
            TokenSlot::Host(_) | TokenSlot::Machines(_) => slot.clone(),
        };
        let mut cached = CachedToken::fresh(tokens.access_token, tokens.expires_in);
        if let TokenSlot::Machines(resource) = &stored_slot {
            cached = cached.with_resource(resource);
        }
        store_token(
            &self.api_base,
            &self.credential,
            &stored_slot,
            cached.clone(),
        )?;
        Ok(cached.access_token)
    }
}

/// The kind of credential this process uses.
pub(super) fn kind() -> Result<AuthKind> {
    Ok(Source::resolve()?.kind())
}

/// Exchanges the current credential's API token for one SVM host resource, narrowed by RFC 9396 `authorization_details`.
pub(super) fn grant_token(
    client: &Client,
    resource: &str,
    authorization_details: &str,
) -> Result<TokenResponse> {
    let source = Source::resolve()?;
    match &source {
        Source::Login(login) => {
            let credential = login.credential();
            let api = login.api_token(client, &credential)?;
            let Some(credentials) = read_credentials()? else {
                return Err(not_logged_in("Not logged in."));
            };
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
        Source::ApiKey(key) => key.grant_token(client, resource, authorization_details),
        Source::Workload(_) => Err(crate::failure(
            "A grant needs an API key: an SVM's own identity cannot narrow a token. Set SI_API_KEY.",
            3,
            Some("grant_needs_api_key"),
        )),
    }
}

/// Revokes one grant's exchanged access token at the authorization server (RFC 7009) with the current credential.
pub(super) fn revoke_grant(client: &Client, token: &str) -> Result<()> {
    let source = Source::resolve()?;
    match &source {
        Source::Login(login) => {
            let endpoint = if let Some(endpoint) = login.credentials.revocation_endpoint.clone() {
                endpoint
            } else {
                discover(client, &login.api_base)?
                    .revocation_endpoint
                    .unwrap_or_else(|| {
                        format!("{}/oauth2/revoke", login.api_base.trim_end_matches('/'))
                    })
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
        Source::ApiKey(key) => {
            let credential = format!("key:{}", key.cache_key);
            let discovery = discovery_for(client, &key.api_base, &credential)?;
            let endpoint = discovery
                .revocation_endpoint
                .ok_or("the authorization server publishes no revocation endpoint")?;
            let authorization = basic_authorization(&key.client_id, &key.secret);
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
    }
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

/// Stores the access token of a completed login in the cache.
pub(super) fn store_login_token(
    api_base: &str,
    login_id: &str,
    access_token: &str,
    expires_in: u64,
) -> Result<()> {
    let token = CachedToken::fresh(access_token.to_owned(), expires_in);
    state::update_entry(api_base, &format!("login:{login_id}"), |entry| {
        entry.api_token = Some(token);
        Ok(())
    })
}

pub(super) fn machines_resource(svm_origin: &str) -> Option<String> {
    let url = url::Url::parse(svm_origin).ok()?;
    let host = url.host_str()?;
    let (label, domain) = host.split_once('.')?;
    if label.split_once('-').is_some_and(|(port, _)| {
        !port.is_empty() && port.len() <= 5 && port.chars().all(|c| c.is_ascii_digit())
    }) {
        return None;
    }
    Some(format!("https://{domain}"))
}

pub(super) fn auth_headers(client: &Client, svm_resource: Option<&str>) -> Result<AuthHeaders> {
    let source = Source::resolve()?;
    let slot = match svm_resource {
        Some(resource) => match machines_resource(resource) {
            Some(machines) => TokenSlot::Machines(machines),
            None => TokenSlot::Host(resource.to_owned()),
        },
        None => TokenSlot::Api,
    };
    let token = source.token(client, &slot)?;
    let api_base = source.api_base().to_owned();
    let credential = source.credential();
    Ok(AuthHeaders {
        authorization: format!("Bearer {token}"),
        login: matches!(source, Source::Login(_)),
        cached: CachedAuthorization {
            api_base,
            credential,
            slot,
        },
    })
}

/// Fetches and caches the machines token of a fresh login when a host template is known for its API origin.
pub(super) fn fetch_login_machines_token(
    client: &Client,
    api_base: &str,
    login_id: &str,
    access_token: &str,
) -> Result<()> {
    let Some(template) = state::any_host_template(api_base)? else {
        return Ok(());
    };
    let sample = format!("https://{}", template.replace("{id}", "x"));
    let Some(resource) = machines_resource(&sample) else {
        return Ok(());
    };
    let Some(credentials) = read_credentials()? else {
        return Ok(());
    };
    if credentials.login_id.as_deref() != Some(login_id) {
        return Ok(());
    }
    let token_endpoint = credentials
        .token_endpoint
        .clone()
        .ok_or("the credentials file has no token endpoint; run si login")?;
    let tokens = exchange_login_token(client, &token_endpoint, access_token, &resource, None)?;
    if let Ok(tokens) = tokens {
        let token =
            CachedToken::fresh(tokens.access_token, tokens.expires_in).with_resource(&resource);
        state::update_entry(api_base, &format!("login:{login_id}"), |entry| {
            entry.machines_token = Some(token);
            Ok(())
        })?;
    }
    Ok(())
}

pub(super) fn expired_login_error() -> Box<dyn std::error::Error> {
    not_logged_in("The login expired.")
}

/// A refused or missing login: `unauthorized`, exit 3, with `si login` as the next step.
pub(super) fn not_logged_in(message: &str) -> Box<dyn std::error::Error> {
    Box::new(crate::Failure {
        message: message.to_owned(),
        code: 3,
        error_code: Some("unauthorized".to_owned()),
        fix: "run si login, or set SI_API_KEY".to_owned(),
        next: Some("si login".to_owned()),
    })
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
