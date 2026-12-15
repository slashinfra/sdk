//! Optional phase timing (`SI_TIMING=1`) and diagnostics (`SI_DIAG`).

use crate::{Result, environment::environment};
use reqwest::{
    Method, Url,
    blocking::{
        Body, Client as ReqwestClient, ClientBuilder, RequestBuilder as ReqwestRequestBuilder,
        Response as ReqwestResponse,
    },
    header::{HeaderMap, HeaderValue},
};
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    fmt::Debug,
    future::Future,
    io::{self, Read, Write},
    pin::Pin,
    sync::{Mutex, OnceLock},
    task::{Context, Poll},
    time::{Duration, Instant},
};
use tower::{Layer, Service};

static ENABLED: OnceLock<bool> = OnceLock::new();
static START: OnceLock<Instant> = OnceLock::new();
static OUTPUT: Mutex<()> = Mutex::new(());

/// Whether phase timing is on; the environment is read once.
pub(crate) fn enabled() -> bool {
    *ENABLED.get_or_init(|| {
        environment().is_ok_and(|environment| environment.si_timing.as_deref() == Some("1"))
    })
}

/// Records the process start for phase offsets; a no-op unless timing is on.
pub(crate) fn start() {
    if enabled() {
        START.get_or_init(Instant::now);
    }
}

fn process_start() -> Instant {
    *START.get_or_init(Instant::now)
}

/// The start of a timed phase, or None when timing is off.
pub(crate) fn started() -> Option<Instant> {
    enabled().then(Instant::now)
}

pub(crate) fn millis(duration: Duration) -> f64 {
    duration.as_secs_f64() * 1000.0
}

/// Writes one phase line to standard error when timing is on.
pub(crate) fn emit(phase: &str, host: Option<&str>, started: Instant, extra: Value) {
    if !enabled() {
        return;
    }
    let mut event = serde_json::Map::new();
    event.insert("si_timing".into(), json!(phase));
    event.insert("host".into(), json!(host));
    event.insert(
        "start_ms".into(),
        json!(millis(started.saturating_duration_since(process_start()))),
    );
    event.insert("ms".into(), json!(millis(started.elapsed())));
    if let Value::Object(fields) = extra {
        event.extend(fields);
    }
    let Ok(line) = serde_json::to_string(&Value::Object(event)) else {
        return;
    };
    let _guard = OUTPUT
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let mut stderr = io::stderr().lock();
    if writeln!(stderr, "{line}").is_err() {
        // A closed standard error must not change the command's output or exit code.
    }
}

/// Writes the final `exit` line with the process exit code.
pub(crate) fn emit_exit(code: u8) {
    if !enabled() {
        return;
    }
    emit("exit", None, process_start(), json!({ "code": code }));
}

/// Writes a token phase served from memory or disk without a request.
pub(crate) fn cached_token() {
    if let Some(started) = started() {
        emit("token", None, started, json!({ "grant": "cached" }));
    }
}

/// The non-empty `SI_DIAG` value, when set.
pub(crate) fn diag() -> Result<Option<String>> {
    Ok(environment()?
        .si_diag
        .clone()
        .filter(|value| !value.is_empty()))
}

fn add_diag(builder: ClientBuilder) -> Result<ClientBuilder> {
    let Some(value) = diag()? else {
        return Ok(builder);
    };
    let value = HeaderValue::from_str(&value)
        .map_err(|error| format!("SI_DIAG is not a valid header value: {error}"))?;
    let mut headers = HeaderMap::new();
    headers.insert("x-si-diag", value);
    Ok(builder.default_headers(headers))
}

/// A reqwest client that times requests and optional TCP+TLS connections.
#[derive(Clone)]
pub(crate) struct Client {
    inner: ReqwestClient,
}

impl Client {
    pub(crate) fn build(builder: ClientBuilder, send_diag: bool) -> Result<Self> {
        let builder = if send_diag {
            add_diag(builder)?
        } else {
            builder
        };
        let builder = if enabled() {
            builder.connector_layer(ConnectLayer)
        } else {
            builder
        };
        Ok(Self {
            inner: builder.build()?,
        })
    }

    pub(crate) fn request<U: AsRef<str>>(&self, method: Method, url: U) -> RequestBuilder {
        let url = url.as_ref();
        let info = if enabled() {
            Some(RequestInfo {
                method: method.as_str().to_owned(),
                host: Url::parse(url)
                    .ok()
                    .and_then(|url| url.host_str().map(str::to_owned)),
                path: path_of(url),
            })
        } else {
            None
        };
        RequestBuilder {
            inner: self.inner.request(method, url),
            info,
        }
    }

    pub(crate) fn get<U: AsRef<str>>(&self, url: U) -> RequestBuilder {
        self.request(Method::GET, url)
    }

    pub(crate) fn post<U: AsRef<str>>(&self, url: U) -> RequestBuilder {
        self.request(Method::POST, url)
    }
}

fn path_of(url: &str) -> String {
    let path = Url::parse(url).map_or_else(|_| "/".into(), |url| url.path().to_owned());
    if path.is_empty() { "/".into() } else { path }
}

struct RequestInfo {
    method: String,
    host: Option<String>,
    path: String,
}

pub(crate) struct RequestBuilder {
    inner: ReqwestRequestBuilder,
    info: Option<RequestInfo>,
}

impl RequestBuilder {
    pub(crate) fn header(self, name: &str, value: impl AsRef<str>) -> Self {
        Self {
            inner: self.inner.header(name, value.as_ref()),
            info: self.info,
        }
    }

    pub(crate) fn body(self, body: impl Into<Body>) -> Self {
        Self {
            inner: self.inner.body(body),
            info: self.info,
        }
    }

    pub(crate) fn json<T: Serialize + ?Sized>(self, body: &T) -> Self {
        Self {
            inner: self.inner.json(body),
            info: self.info,
        }
    }

    pub(crate) fn send(self) -> reqwest::Result<Response> {
        let Some(info) = self.info else {
            return self.inner.send().map(Response::untimed);
        };
        let started = Instant::now();
        match self.inner.send() {
            Ok(inner) => {
                let headers_at = Instant::now();
                let headers_ms = millis(headers_at.saturating_duration_since(started));
                let status = inner.status().as_u16();
                let record = Record {
                    method: info.method,
                    host: info.host,
                    path: info.path,
                    started,
                    headers_at,
                    headers_ms,
                    status,
                    server_timing: header(&inner, "server-timing"),
                    wake: header(&inner, "x-si-wake"),
                };
                Ok(Response {
                    inner,
                    record: Guard(Some(record)),
                })
            }
            Err(error) => {
                emit(
                    "request",
                    info.host.as_deref(),
                    started,
                    json!({
                        "method": info.method,
                        "path": info.path,
                        "status": Value::Null,
                        "headers_ms": millis(started.elapsed()),
                    }),
                );
                Err(error)
            }
        }
    }
}

fn header(response: &ReqwestResponse, name: &str) -> Option<String> {
    response
        .headers()
        .get(name)
        .and_then(|value| value.to_str().ok())
        .map(str::to_owned)
}

struct Record {
    method: String,
    host: Option<String>,
    path: String,
    started: Instant,
    headers_at: Instant,
    headers_ms: f64,
    status: u16,
    server_timing: Option<String>,
    wake: Option<String>,
}

impl Record {
    fn emit(self, body_ms: Option<f64>) {
        let mut extra = serde_json::Map::new();
        extra.insert("method".into(), json!(self.method));
        extra.insert("path".into(), json!(self.path));
        extra.insert("status".into(), json!(self.status));
        extra.insert("headers_ms".into(), json!(self.headers_ms));
        if let Some(body_ms) = body_ms {
            extra.insert("body_ms".into(), json!(body_ms));
        }
        if let Some(server_timing) = self.server_timing {
            extra.insert("server_timing".into(), json!(server_timing));
        }
        if let Some(wake) = self.wake {
            extra.insert("wake".into(), json!(wake));
        }
        emit("request", self.host.as_deref(), self.started, extra.into());
    }

    fn body_ms(&self) -> f64 {
        millis(self.headers_at.elapsed())
    }
}

struct Guard(Option<Record>);

impl Drop for Guard {
    fn drop(&mut self) {
        if let Some(record) = self.0.take() {
            record.emit(None);
        }
    }
}

pub(crate) struct Response {
    inner: ReqwestResponse,
    record: Guard,
}

impl Response {
    fn untimed(inner: ReqwestResponse) -> Self {
        Self {
            inner,
            record: Guard(None),
        }
    }

    pub(crate) fn status(&self) -> reqwest::StatusCode {
        self.inner.status()
    }

    pub(crate) fn headers(&self) -> &reqwest::header::HeaderMap {
        self.inner.headers()
    }

    pub(crate) fn url(&self) -> &Url {
        self.inner.url()
    }

    pub(crate) fn content_length(&self) -> Option<u64> {
        self.inner.content_length()
    }

    pub(crate) fn text(self) -> reqwest::Result<String> {
        let Self { inner, mut record } = self;
        let result = inner.text();
        if let Some(record) = record.0.take() {
            let body_ms = record.body_ms();
            record.emit(Some(body_ms));
        }
        result
    }
}

impl Read for Response {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let result = self.inner.read(buffer);
        if matches!(&result, Ok(0) | Err(_))
            && let Some(record) = self.record.0.take()
        {
            let body_ms = record.body_ms();
            record.emit(Some(body_ms));
        }
        result
    }
}

#[derive(Clone)]
struct ConnectLayer;

impl<S> Layer<S> for ConnectLayer {
    type Service = ConnectService<S>;

    fn layer(&self, inner: S) -> Self::Service {
        ConnectService { inner }
    }
}

#[derive(Clone)]
struct ConnectService<S> {
    inner: S,
}

struct ConnectFuture<F> {
    inner: F,
    started: Option<Instant>,
    host: Option<String>,
}

impl<S, R> Service<R> for ConnectService<S>
where
    S: Service<R>,
    R: Debug,
    S::Future: Unpin,
{
    type Response = S::Response;
    type Error = S::Error;
    type Future = ConnectFuture<S::Future>;

    fn poll_ready(
        &mut self,
        context: &mut Context<'_>,
    ) -> Poll<std::result::Result<(), Self::Error>> {
        self.inner.poll_ready(context)
    }

    fn call(&mut self, request: R) -> Self::Future {
        let host = connector_host(&request);
        ConnectFuture {
            inner: self.inner.call(request),
            started: Some(Instant::now()),
            host,
        }
    }
}

// reqwest's connector request wrapper has no public accessor for its URI; its Debug form is the URI.
fn connector_host<R: Debug>(request: &R) -> Option<String> {
    let text = format!("{request:?}");
    let uri = text.strip_prefix("Unnameable(")?.strip_suffix(')')?;
    Url::parse(uri).ok()?.host_str().map(str::to_owned)
}

impl<F: Future + Unpin> Future for ConnectFuture<F> {
    type Output = F::Output;

    fn poll(self: Pin<&mut Self>, context: &mut Context<'_>) -> Poll<Self::Output> {
        let this = self.get_mut();
        match Pin::new(&mut this.inner).poll(context) {
            Poll::Pending => Poll::Pending,
            Poll::Ready(output) => {
                if let Some(started) = this.started.take() {
                    emit("connect", this.host.as_deref(), started, json!({}));
                }
                Poll::Ready(output)
            }
        }
    }
}
