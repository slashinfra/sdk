use crate::{Result, client::Connection, json::write_json, usage};
use serde_json::json;
use std::{
    io::{self, Read, Write},
    net::{TcpListener, TcpStream},
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};
use tungstenite::{Message, client::IntoClientRequest, stream::MaybeTlsStream};

/// Cloudflare closes an idle WebSocket after about 100 s; a ping every 30 s keeps a quiet forward open.
const PING_EVERY: Duration = Duration::from_secs(30);
/// How long one side waits for bytes before the other side is polled.
const POLL: Duration = Duration::from_millis(10);
const WRITE_TIMEOUT: Duration = Duration::from_secs(30);

/// One forwarded port: the TCP port of the SVM and the local port that reaches it.
#[derive(Clone, Copy)]
struct Target {
    port: u16,
    local: u16,
}

/// Runs `si svm port forward`: listens on `127.0.0.1` and carries each connection to a port of the SVM over one WebSocket.
pub(super) fn run(
    svm: Option<&String>,
    specs: &[String],
    json_output: bool,
    stdio: bool,
    project: Option<&str>,
) -> Result<u8> {
    let (svm, specs) = match (svm.map(String::as_str), specs) {
        (Some(svm), []) => (None, vec![svm.to_owned()]),
        (None, []) => return Err(usage("give a port; run si svm port forward --help")),
        (svm, specs) => (svm, specs.to_vec()),
    };
    if stdio {
        if json_output {
            return Err(usage(
                "--stdio carries the stream on standard output; drop --json",
            ));
        }
        if specs.len() != 1 || specs.iter().any(|spec| spec.contains(':')) {
            return Err(usage(
                "--stdio carries exactly one port, as in si svm port forward --stdio <svm> 22",
            ));
        }
        let spec = specs.first().ok_or_else(|| usage("give a port"))?;
        let port = port_of(spec, spec)?;
        return stdio_stream(&Connection::svm(svm, project)?, port);
    }
    let targets = specs
        .iter()
        .map(|spec| target(spec))
        .collect::<Result<Vec<_>>>()?;
    let (connection, id) = Connection::svm_target(svm, project)?;
    let mut bound = Vec::new();
    for target in &targets {
        bound.push((*target, bind(*target)?));
    }
    if json_output {
        write_json(&json!({
            "svm": id,
            "forwards": targets
                .iter()
                .map(|target| json!({"port": target.port, "local": target.local}))
                .collect::<Vec<_>>(),
        }))?;
    } else {
        for target in &targets {
            eprintln!("127.0.0.1:{} -> SVM {id}:{}", target.local, target.port);
        }
        eprintln!("Ctrl-C closes every forward");
    }

    let stopped = Arc::new(AtomicBool::new(false));
    let signals = [
        signal_hook::flag::register(signal_hook::consts::SIGINT, stopped.clone())?,
        signal_hook::flag::register(signal_hook::consts::SIGTERM, stopped.clone())?,
        signal_hook::flag::register(signal_hook::consts::SIGHUP, stopped.clone())?,
    ];
    let workers = bound
        .into_iter()
        .map(|(target, listener)| {
            let connection = connection.clone();
            let stopped = stopped.clone();
            std::thread::spawn(move || listen(target, &listener, &connection, &stopped))
        })
        .collect::<Vec<_>>();
    while !stopped.load(Ordering::Relaxed) {
        std::thread::sleep(Duration::from_millis(100));
    }
    for signal in signals {
        signal_hook::low_level::unregister(signal);
    }
    for worker in workers {
        // A listener thread only ends when its port cannot be served; the main thread already has its result.
        if worker.join().is_err() {
            eprintln!("a forward listener stopped unexpectedly");
        }
    }
    Ok(0)
}

/// The `--stdio` form carries the stream of an SSH `ProxyCommand` between standard input and output.
fn stdio_stream(connection: &Connection, port: u16) -> Result<u8> {
    let url = format!(
        "{}/_/forward/{port}",
        websocket_base(&connection.request_base())
    );
    let (sender, receiver) = mpsc::sync_channel(4);
    std::thread::spawn(move || read_stdin(&sender));
    pipe(
        &url,
        connection,
        Stdin {
            receiver,
            pending: Vec::new(),
        },
        io::stdout().lock(),
        &AtomicBool::new(false),
    )?;
    Ok(0)
}

/// A channel of the standard input thread, read with the socket's polling timeout.
struct Stdin {
    receiver: mpsc::Receiver<Vec<u8>>,
    pending: Vec<u8>,
}

impl Read for Stdin {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        if self.pending.is_empty() {
            match self.receiver.recv_timeout(POLL) {
                Ok(bytes) => self.pending = bytes,
                Err(mpsc::RecvTimeoutError::Timeout) => {
                    return Err(io::Error::from(io::ErrorKind::WouldBlock));
                }
                Err(mpsc::RecvTimeoutError::Disconnected) => return Ok(0),
            }
        }
        let count = self.pending.len().min(buffer.len());
        for (target, byte) in buffer.iter_mut().zip(self.pending.drain(..count)) {
            *target = byte;
        }
        Ok(count)
    }
}

/// Standard input cannot take a read timeout, so a thread hands its bytes to the socket loop.
fn read_stdin(sender: &mpsc::SyncSender<Vec<u8>>) {
    let mut stdin = io::stdin().lock();
    let mut buffer = vec![0; 65536];
    loop {
        match stdin.read(&mut buffer) {
            Ok(0) => return,
            Ok(count) => {
                let bytes = buffer.iter().take(count).copied().collect::<Vec<u8>>();
                if sender.send(bytes).is_err() {
                    return;
                }
            }
            Err(error) => {
                eprintln!("forward: cannot read standard input: {error}");
                return;
            }
        }
    }
}

/// `3000` forwards the same local port; `5432:15432` forwards SVM port 5432 to local port 15432.
fn target(spec: &str) -> Result<Target> {
    if let Some((port, local)) = spec.split_once(':') {
        return Ok(Target {
            port: port_of(port, spec)?,
            local: port_of(local, spec)?,
        });
    }
    let port = port_of(spec, spec)?;
    Ok(Target { port, local: port })
}

fn port_of(value: &str, spec: &str) -> Result<u16> {
    value
        .parse::<u16>()
        .ok()
        .filter(|port| *port > 0)
        .ok_or_else(|| {
            usage(format!(
                "<port>[:<local>] is a port from 1 to 65535; got \"{spec}\""
            ))
        })
}

fn bind(target: Target) -> Result<TcpListener> {
    let listener =
        TcpListener::bind(("127.0.0.1", target.local)).map_err(|error| -> Box<dyn std::error::Error> {
            if error.kind() == io::ErrorKind::AddrInUse {
                format!(
                    "local port {} is in use; forward SVM port {} to another local port with {}:<local>",
                    target.local, target.port, target.port
                )
                .into()
            } else {
                format!("cannot listen on 127.0.0.1:{}: {error}", target.local).into()
            }
        })?;
    listener.set_nonblocking(true)?;
    Ok(listener)
}

/// An SVM host may answer plain HTTP on a local origin; the forward route is the same host over a WebSocket.
fn websocket_base(base: &str) -> String {
    base.replacen("https://", "wss://", 1)
        .replacen("http://", "ws://", 1)
}

fn listen(
    target: Target,
    listener: &TcpListener,
    connection: &Connection,
    stopped: &Arc<AtomicBool>,
) {
    let url = format!(
        "{}/_/forward/{}",
        websocket_base(&connection.request_base()),
        target.port
    );
    loop {
        if stopped.load(Ordering::Relaxed) {
            return;
        }
        match listener.accept() {
            Ok((stream, _)) => {
                let url = url.clone();
                let connection = connection.clone();
                let stopped = Arc::clone(stopped);
                std::thread::spawn(move || {
                    if let Err(error) = tcp_stream(&url, &connection, stream, &stopped) {
                        eprintln!("forward {}: {error}", target.port);
                    }
                });
            }
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                std::thread::sleep(Duration::from_millis(25));
            }
            Err(error) => {
                eprintln!(
                    "forward {}: cannot accept a connection: {error}",
                    target.port
                );
                return;
            }
        }
    }
}

/// Carries one accepted TCP connection over its own WebSocket until either side closes.
fn tcp_stream(
    url: &str,
    connection: &Connection,
    stream: TcpStream,
    stopped: &AtomicBool,
) -> Result<()> {
    stream.set_read_timeout(Some(POLL))?;
    stream.set_write_timeout(Some(WRITE_TIMEOUT))?;
    pipe(url, connection, stream.try_clone()?, stream, stopped)
}

/// Moves bytes both ways between a stream and a WebSocket until either side closes.
fn pipe(
    url: &str,
    connection: &Connection,
    mut input: impl Read,
    mut output: impl Write,
    stopped: &AtomicBool,
) -> Result<()> {
    let started = crate::timing::started();
    let mut refreshed = false;
    let mut socket = loop {
        let headers = crate::oauth::auth_headers(
            &connection.client,
            connection.request_resource().as_deref(),
        )?;
        let mut request = url.into_client_request()?;
        request
            .headers_mut()
            .insert("user-agent", crate::client::user_agent().parse()?);
        let authorization: tungstenite::http::HeaderValue = headers.authorization.parse()?;
        // The SVM host reads `authorization`; `x-si-authorization` is the forward route's own key header.
        request
            .headers_mut()
            .insert("authorization", authorization.clone());
        request
            .headers_mut()
            .insert("x-si-authorization", authorization);
        if let Some(value) = crate::timing::diag()? {
            request.headers_mut().insert("x-si-diag", value.parse()?);
        }
        match tungstenite::connect(request) {
            Ok((socket, _)) => break socket,
            Err(error) => {
                if !refreshed
                    && let tungstenite::Error::Http(response) = &error
                    && crate::oauth::is_invalid_token(response.status(), response.headers())
                    && headers.invalidate()?
                {
                    refreshed = true;
                    continue;
                }
                if headers.login
                    && let tungstenite::Error::Http(response) = &error
                    && response.status().as_u16() == 401
                    && crate::oauth::is_invalid_token(response.status(), response.headers())
                {
                    return Err(crate::oauth::expired_login_error());
                }
                return Err(refused(error));
            }
        }
    };
    if let Some(started) = started {
        let host = url::Url::parse(url)
            .ok()
            .and_then(|url| url.host_str().map(str::to_owned));
        crate::timing::emit("websocket", host.as_deref(), started, json!({}));
    }
    tune(&mut socket)?;

    let mut buffer = vec![0; 65536];
    let mut input_open = true;
    let mut last_ping = Instant::now();
    loop {
        if stopped.load(Ordering::Relaxed) {
            return Ok(());
        }
        if last_ping.elapsed() >= PING_EVERY {
            socket.send(Message::Ping(Vec::new().into()))?;
            last_ping = Instant::now();
        }
        match socket.read() {
            Ok(Message::Binary(bytes)) => {
                output.write_all(&bytes)?;
                output.flush()?;
            }
            Ok(Message::Close(_)) | Err(tungstenite::Error::ConnectionClosed) => return Ok(()),
            Ok(_) => {}
            Err(tungstenite::Error::Io(error))
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) => {}
            Err(error) => return Err(error.into()),
        }
        if !input_open {
            continue;
        }
        match input.read(&mut buffer) {
            Ok(0) => {
                input_open = false;
                socket.close(None)?;
            }
            Ok(count) => {
                let bytes = buffer.iter().take(count).copied().collect::<Vec<u8>>();
                socket.send(Message::Binary(bytes.into()))?;
            }
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) => {}
            Err(error) => return Err(error.into()),
        }
    }
}

fn tune(socket: &mut tungstenite::WebSocket<MaybeTlsStream<TcpStream>>) -> Result<()> {
    let stream = match socket.get_mut() {
        MaybeTlsStream::Plain(stream) => stream,
        MaybeTlsStream::Rustls(stream) => &mut stream.sock,
        _ => return Err("unsupported forward TLS transport".into()),
    };
    stream.set_read_timeout(Some(POLL))?;
    stream.set_write_timeout(Some(WRITE_TIMEOUT))?;
    Ok(())
}

/// The refusal of a forward arrives before the upgrade, as an HTTP status with a short text.
fn refused(error: tungstenite::Error) -> Box<dyn std::error::Error> {
    let tungstenite::Error::Http(response) = &error else {
        return error.into();
    };
    if response.status().as_u16() == 401 {
        return crate::oauth::not_logged_in("Not logged in, or the key was revoked.");
    }
    let body = response.body().as_ref().map_or_else(String::new, |bytes| {
        String::from_utf8_lossy(bytes).trim().to_string()
    });
    if body.is_empty() {
        return format!("the SVM answered HTTP {}", response.status().as_u16()).into();
    }
    body.into()
}
