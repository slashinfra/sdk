#![allow(dead_code)]
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    fmt::Write as _,
    io::{Read, Write},
    net::{TcpListener, TcpStream},
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
    process::Command,
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

pub(crate) type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

pub(crate) fn now_seconds() -> i64 {
    i64::try_from(
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs(),
    )
    .unwrap_or(0)
}

pub(crate) fn rfc3339(seconds: i64) -> String {
    chrono::DateTime::from_timestamp(seconds, 0).map_or_else(String::new, |date| {
        date.to_rfc3339_opts(chrono::SecondsFormat::Secs, true)
    })
}

#[derive(Clone)]
pub(crate) struct Request {
    pub(crate) method: String,
    pub(crate) path: String,
    pub(crate) headers: HashMap<String, String>,
    pub(crate) body: Vec<u8>,
}

impl Request {
    pub(crate) fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .get(&name.to_ascii_lowercase())
            .map(String::as_str)
    }

    pub(crate) fn form(&self) -> HashMap<String, String> {
        url::form_urlencoded::parse(&self.body)
            .into_owned()
            .collect()
    }
}

pub(crate) struct Reply {
    status: u16,
    headers: Vec<(String, String)>,
    body: Vec<u8>,
}

impl Reply {
    #[allow(clippy::needless_pass_by_value)]
    pub(crate) fn json(status: u16, body: Value) -> Self {
        Self {
            status,
            headers: vec![("Content-Type".into(), "application/json".into())],
            body: body.to_string().into_bytes(),
        }
    }

    pub(crate) fn empty(status: u16) -> Self {
        Self {
            status,
            headers: Vec::new(),
            body: Vec::new(),
        }
    }

    #[allow(clippy::needless_pass_by_value)]
    pub(crate) fn bytes(status: u16, body: Vec<u8>) -> Self {
        Self {
            status,
            headers: Vec::new(),
            body,
        }
    }

    pub(crate) fn with_header(mut self, name: &str, value: &str) -> Self {
        self.headers.push((name.into(), value.into()));
        self
    }
}

pub(crate) struct FakeServer {
    pub(crate) base: String,
    requests: Arc<Mutex<Vec<Request>>>,
    failures: Arc<Mutex<Vec<String>>>,
    stop: Arc<AtomicBool>,
    handle: Option<thread::JoinHandle<()>>,
}

impl FakeServer {
    pub(crate) fn start<F>(handler: F) -> Self
    where
        F: Fn(&Request, &str, &mut Vec<String>) -> Reply + Send + Sync + 'static,
    {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind fake server");
        let base = format!("http://{}", listener.local_addr().expect("address"));
        listener.set_nonblocking(true).expect("nonblocking");
        let requests = Arc::new(Mutex::new(Vec::new()));
        let failures = Arc::new(Mutex::new(Vec::new()));
        let stop = Arc::new(AtomicBool::new(false));
        let requests_thread = Arc::clone(&requests);
        let failures_thread = Arc::clone(&failures);
        let stop_thread = Arc::clone(&stop);
        let base_thread = base.clone();
        let handle = thread::spawn(move || {
            while !stop_thread.load(Ordering::Relaxed) {
                match listener.accept() {
                    Ok((stream, _)) => {
                        if stream.set_nonblocking(false).is_err() {
                            continue;
                        }
                        if let Ok(request) = read_request(stream.try_clone().expect("clone stream"))
                        {
                            requests_thread
                                .lock()
                                .expect("requests lock")
                                .push(request.clone());
                            let mut problems = Vec::new();
                            let reply = handler(&request, &base_thread, &mut problems);
                            failures_thread
                                .lock()
                                .expect("failures lock")
                                .extend(problems);
                            write_reply(stream, &reply);
                        }
                    }
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        thread::sleep(Duration::from_millis(2));
                    }
                    Err(_) => break,
                }
            }
        });
        Self {
            base,
            requests,
            failures,
            stop,
            handle: Some(handle),
        }
    }

    pub(crate) fn requests(&self) -> Vec<Request> {
        self.requests.lock().expect("requests lock").clone()
    }

    pub(crate) fn failures(&self) -> Vec<String> {
        self.failures.lock().expect("failures lock").clone()
    }

    pub(crate) fn assert_clean(&self) {
        let failures = self.failures();
        assert!(failures.is_empty(), "fake server failures: {failures:#?}");
    }
}

impl Drop for FakeServer {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if let Some(handle) = self.handle.take()
            && let Err(error) = handle.join()
        {
            eprintln!("fake server thread failed: {error:?}");
        }
    }
}

fn read_request(mut stream: TcpStream) -> Result<Request> {
    stream.set_read_timeout(Some(Duration::from_secs(3)))?;
    let mut bytes = Vec::new();
    let mut chunk = [0u8; 4096];
    let header_end = loop {
        let count = stream.read(&mut chunk)?;
        if count == 0 {
            return Err("incomplete request".into());
        }
        bytes.extend_from_slice(&chunk[..count]);
        if let Some(end) = bytes.windows(4).position(|part| part == b"\r\n\r\n") {
            break end;
        }
    };
    let head = String::from_utf8_lossy(&bytes[..header_end]).into_owned();
    let mut lines = head.split("\r\n");
    let first = lines.next().ok_or("missing request line")?;
    let mut parts = first.split_whitespace();
    let method = parts.next().ok_or("missing method")?.to_owned();
    let path = parts.next().ok_or("missing path")?.to_owned();
    let mut headers = HashMap::new();
    for line in lines {
        if let Some((name, value)) = line.split_once(':') {
            headers.insert(name.trim().to_ascii_lowercase(), value.trim().to_owned());
        }
    }
    let length = headers
        .get("content-length")
        .and_then(|value| value.parse::<usize>().ok())
        .unwrap_or(0);
    let body_start = header_end + 4;
    while bytes.len() < body_start + length {
        let count = stream.read(&mut chunk)?;
        if count == 0 {
            break;
        }
        bytes.extend_from_slice(&chunk[..count]);
    }
    let body = bytes
        .get(body_start..body_start + length)
        .unwrap_or(&[])
        .to_vec();
    Ok(Request {
        method,
        path,
        headers,
        body,
    })
}

fn write_reply(mut stream: TcpStream, reply: &Reply) {
    let reason = match reply.status {
        200 => "OK",
        201 => "Created",
        204 => "No Content",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        500 => "Internal Server Error",
        _ => "Response",
    };
    let mut text = format!(
        "HTTP/1.1 {} {reason}\r\nContent-Length: {}\r\nConnection: close\r\n",
        reply.status,
        reply.body.len()
    );
    for (name, value) in &reply.headers {
        writeln!(&mut text, "{name}: {value}\r").unwrap();
    }
    text.push_str("\r\n");
    let written = stream
        .write_all(text.as_bytes())
        .and_then(|()| stream.write_all(&reply.body))
        .and_then(|()| stream.flush());
    if let Err(error) = written {
        eprintln!("fake server write failed: {error}");
    }
}

pub(crate) fn discovery(req: &Request, base: &str) -> Option<Reply> {
    match (
        req.method.as_str(),
        req.path.split('?').next().unwrap_or(req.path.as_str()),
    ) {
        ("GET", "/.well-known/oauth-protected-resource") => Some(Reply::json(
            200,
            json!({"resource": base, "authorization_servers": [base]}),
        )),
        ("GET", "/.well-known/oauth-authorization-server") => Some(Reply::json(
            200,
            json!({
                "issuer": base,
                "token_endpoint": format!("{base}/oauth2/token"),
                "revocation_endpoint": format!("{base}/oauth2/revoke"),
                "device_authorization_endpoint": format!("{base}/device/code"),
            }),
        )),
        _ => None,
    }
}

pub(crate) fn credentials_path(directory: &Path) -> PathBuf {
    directory.join("credentials.json")
}

pub(crate) const TEST_LOGIN_ID: &str = "0123456789abcdef0123456789abcdef";

pub(crate) fn cache_path(directory: &Path) -> PathBuf {
    directory.join("cache.json")
}

pub(crate) fn write_cache(directory: &Path, value: &Value) {
    let path = cache_path(directory);
    std::fs::create_dir_all(directory).expect("create config dir");
    let mut file = std::fs::File::create(&path).expect("create cache");
    file.write_all(
        serde_json::to_string_pretty(value)
            .expect("json")
            .as_bytes(),
    )
    .expect("write cache");
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).expect("mode");
}

pub(crate) fn credentials_with_login(
    directory: &Path,
    base: &str,
    access_token: &str,
    access_expires_at: i64,
    refresh_token: &str,
) -> Value {
    let value = json!({
        "issuer": base,
        "token_endpoint": format!("{base}/oauth2/token"),
        "revocation_endpoint": format!("{base}/oauth2/revoke"),
        "api_url": base,
        "login_id": TEST_LOGIN_ID,
        "refresh_token": refresh_token,
        "email": "ana@example.com",
        "org": "acme",
        "role": "owner",
    });
    write_credentials(directory, &value);
    let mut entries = serde_json::Map::new();
    entries.insert(
        format!("{base}|login:{TEST_LOGIN_ID}"),
        json!({
            "api_token": {
                "access_token": access_token,
                "expires_at": rfc3339(access_expires_at),
            },
            "svm_tokens": {},
            "names": {},
        }),
    );
    write_cache(directory, &json!({"entries": entries}));
    value
}

pub(crate) fn write_credentials(directory: &Path, value: &Value) {
    let path = credentials_path(directory);
    std::fs::create_dir_all(directory).expect("create config dir");
    let mut file = std::fs::File::create(&path).expect("create credentials");
    file.write_all(
        serde_json::to_string_pretty(value)
            .expect("json")
            .as_bytes(),
    )
    .expect("write credentials");
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).expect("mode");
}

/// Checks one request of a login: a request to the authorization server (`/oauth2/…`, `/device/…`) carries no `Authorization`, and every
/// other request carries `Bearer <token>`.
pub(crate) fn check_bearer(req: &Request, problems: &mut Vec<String>) {
    let authorization = req.header("authorization");
    let authorization_server = req.path.starts_with("/oauth2/") || req.path.starts_with("/device/");
    let valid = if authorization_server {
        authorization.is_none()
    } else {
        authorization.is_some_and(|value| {
            value
                .strip_prefix("Bearer ")
                .is_some_and(|token| !token.is_empty())
        })
    };
    if !valid {
        problems.push(format!(
            "authorization {authorization:?} on {} {}",
            req.method, req.path
        ));
    }
}

pub(crate) fn si_command(directory: &Path, base: &str) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_si"));
    command
        .env("SI_CONFIG_DIR", directory)
        .env("SI_API_URL", base)
        .env("SI_TELEMETRY", "0")
        .env("SI_TEST_DOWNLOAD_ORIGIN", "http://127.0.0.1:1")
        .env("NO_COLOR", "1")
        .env_remove("SI_API_KEY")
        .env_remove("SI_TIMING")
        .env_remove("SI_DIAG")
        .env_remove("SI_TEST_SVM_ORIGIN")
        .env_remove("SI_TEST_SVM_IDENTITY_PATH")
        .env_remove("SI_TEST_LOGIN_POLL_MS")
        .env_remove("SI_TEST_LOGIN_WINDOW_MS")
        .env_remove("SI_PROJECT")
        .env_remove("SSH_CONNECTION")
        .env_remove("SSH_TTY")
        .env_remove("CI");
    command
}

pub(crate) fn parse_json(bytes: &[u8]) -> Value {
    serde_json::from_slice(bytes).unwrap_or(Value::Null)
}
