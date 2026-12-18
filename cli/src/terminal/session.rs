use super::{
    require_terminal,
    tty::{RawTerminal, ResetModes, reset_modes, status, write_output},
};
use crate::{Result, client::Connection, environment::environment};
use serde_json::json;
use std::{
    io::{self, Read},
    net::TcpStream,
    sync::{
        Arc, OnceLock,
        atomic::{AtomicBool, Ordering},
        mpsc::{Receiver, sync_channel},
    },
    time::{Duration, Instant},
};
use tungstenite::{Message, client::IntoClientRequest, stream::MaybeTlsStream};

type Socket = tungstenite::WebSocket<MaybeTlsStream<TcpStream>>;

/// How a terminal session ended.
pub(super) enum End {
    Finished(u8),
    Interrupted,
    Stopped,
    Slept,
    Lost(String),
}

/// A plain program runs again as a new program after a reconnect; a persistent terminal reattaches to the same one.
#[derive(Clone, Copy)]
pub(super) enum SessionMode<'a> {
    Plain(&'a str),
    Persistent,
}

pub(super) fn run_session(
    url: &str,
    reconnect_url: &str,
    connection: &Connection,
    mode: SessionMode<'_>,
    keep_awake: bool,
) -> Result<End> {
    require_terminal()?;
    let stopped = Arc::new(AtomicBool::new(false));
    let resized = Arc::new(AtomicBool::new(true));
    let signals = [
        signal_hook::flag::register(signal_hook::consts::SIGTERM, stopped.clone())?,
        signal_hook::flag::register(signal_hook::consts::SIGHUP, stopped.clone())?,
        signal_hook::flag::register(signal_hook::consts::SIGWINCH, resized.clone())?,
    ];
    let presence = if keep_awake {
        Some(Duration::from_secs(presence_period()?))
    } else {
        None
    };
    let result = session(
        url,
        reconnect_url,
        connection,
        mode,
        &stopped,
        &resized,
        presence,
    );
    for signal in signals {
        signal_hook::low_level::unregister(signal);
    }
    result
}

fn session(
    url: &str,
    reconnect_url: &str,
    connection: &Connection,
    mode: SessionMode<'_>,
    stopped: &AtomicBool,
    resized: &AtomicBool,
    presence: Option<Duration>,
) -> Result<End> {
    let mut socket = first_connect(url, connection)?;
    set_timeouts(&mut socket)?;
    let (sender, receiver) = sync_channel(16);
    std::thread::spawn(move || {
        let mut input = io::stdin().lock();
        loop {
            let mut bytes = vec![0; 65536];
            match input.read(&mut bytes) {
                Ok(0) => return,
                Ok(count) => {
                    bytes.truncate(count);
                    if sender.send(Ok(bytes)).is_err() {
                        return;
                    }
                }
                Err(error) => {
                    if let Err(failure) = sender.send(Err(error)) {
                        eprintln!("cannot send terminal error: {failure}");
                    }
                    return;
                }
            }
        }
    });
    crossterm::terminal::enable_raw_mode()?;
    let terminal = RawTerminal;
    let _reset = ResetModes;
    let mut pending = Vec::new();
    let liveness = Duration::from_secs(liveness_limit()?);
    let mut last_error;
    loop {
        last_error = match run(&mut socket, &receiver, stopped, resized, liveness, presence)? {
            Ended::Finished(code) => {
                reset_modes()?;
                if stopped.load(Ordering::Relaxed) {
                    return Ok(End::Stopped);
                }
                return Ok(End::Finished(code));
            }
            Ended::Slept => {
                reset_modes()?;
                drop(terminal);
                return Ok(End::Slept);
            }
            Ended::Lost(error) => {
                reset_modes()?;
                error
            }
        };
        let dropped = Instant::now();
        let limit = Duration::from_secs(reconnect_limit()?);
        let mut attempt = 0u32;
        loop {
            match wait(
                1u64 << attempt.min(3),
                dropped,
                limit,
                &receiver,
                stopped,
                &mut pending,
            )? {
                Wait::Elapsed => (),
                Wait::Interrupted => return Ok(End::Interrupted),
                Wait::Stopped => return Ok(End::Stopped),
                Wait::Expired => {
                    reset_modes()?;
                    status("")?;
                    return Ok(End::Lost(format!("connection lost: {last_error}")));
                }
            }
            if stopped.load(Ordering::Relaxed) {
                return Ok(End::Stopped);
            }
            status("connection lost, reconnecting (Ctrl+C to quit)")?;
            let (headers, result) = connect_cached(reconnect_url, connection)?;
            match result {
                Ok(mut reconnected) => {
                    set_timeouts(&mut reconnected)?;
                    if interrupted(&receiver, &mut pending)? {
                        return Ok(End::Interrupted);
                    }
                    match mode {
                        SessionMode::Plain(program) => status(&format!(
                            "reconnected: the previous {program} ended, this is a new one"
                        ))?,
                        SessionMode::Persistent => status("")?,
                    }
                    socket = reconnected;
                    break;
                }
                Err(tungstenite::Error::Http(response)) if response.status().as_u16() < 500 => {
                    status("")?;
                    if response.status().as_u16() == 401 {
                        if headers.login
                            && crate::oauth::is_invalid_token(response.status(), response.headers())
                        {
                            return Err(crate::oauth::expired_login_error());
                        }
                        return Err(crate::oauth::not_logged_in(
                            "Not logged in, or the key was revoked.",
                        ));
                    }
                    return Err(format!(
                        "the SVM answered HTTP {}; run si svm ls",
                        response.status().as_u16()
                    )
                    .into());
                }
                Err(error) => {
                    last_error = error.to_string();
                    attempt = attempt.saturating_add(1);
                }
            }
        }
    }
}

enum Ended {
    Finished(u8),
    /// The server closed with 4001: the SVM went to sleep, so reconnecting would only wake it.
    Slept,
    Lost(String),
}

fn run(
    socket: &mut Socket,
    receiver: &Receiver<io::Result<Vec<u8>>>,
    stopped: &AtomicBool,
    resized: &AtomicBool,
    liveness: Duration,
    presence: Option<Duration>,
) -> Result<Ended> {
    resized.store(true, Ordering::Relaxed);
    let mut last_frame = Instant::now();
    let mut next_presence = Instant::now();
    loop {
        if stopped.load(Ordering::Relaxed) {
            return Ok(Ended::Finished(1));
        }
        if resized.swap(false, Ordering::Relaxed) {
            let (columns, rows) = crossterm::terminal::size().unwrap_or((80, 24));
            let size = serde_json::json!({"cols":if columns == 0 { 80 } else { columns },"rows":if rows == 0 { 24 } else { rows }});
            if let Err(error) = socket.send(Message::Text(size.to_string().into())) {
                return Ok(Ended::Lost(format!("terminal connection failed: {error}")));
            }
        }
        if let Some(period) = presence
            && Instant::now() >= next_presence
        {
            if let Err(error) = socket.send(Message::Text(r#"{"present":true}"#.into())) {
                return Ok(Ended::Lost(format!("terminal connection failed: {error}")));
            }
            next_presence = Instant::now() + period;
        }
        while let Ok(input) = receiver.try_recv() {
            if let Err(error) = socket.send(Message::Binary(input?.into())) {
                return Ok(Ended::Lost(format!("terminal connection failed: {error}")));
            }
        }
        let message = socket.read();
        if message.is_ok() {
            last_frame = Instant::now();
        }
        match message {
            Ok(Message::Binary(bytes)) => {
                write_output(&bytes)?;
            }
            Ok(Message::Text(text)) => {
                write_output(text.as_bytes())?;
            }
            Ok(Message::Close(frame)) => {
                match frame.map(|frame| u16::from(frame.code)) {
                    Some(1000) => return Ok(Ended::Finished(0)),
                    Some(4001) => return Ok(Ended::Slept),
                    _ => (),
                }
                return Ok(Ended::Lost(
                    "the endpoint closed the terminal connection".into(),
                ));
            }
            Ok(_) => (),
            Err(tungstenite::Error::Io(error))
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) =>
            {
                if last_frame.elapsed() >= liveness {
                    return Ok(Ended::Lost(format!(
                        "no answer from the SVM for {} s",
                        liveness.as_secs()
                    )));
                }
            }
            Err(error) => return Ok(Ended::Lost(error.to_string())),
        }
    }
}

fn first_connect(url: &str, connection: &Connection) -> Result<Socket> {
    let (headers, result) = connect_cached(url, connection)?;
    match result {
        Ok(socket) => Ok(socket),
        Err(tungstenite::Error::Http(response)) if response.status().as_u16() < 500 => {
            if response.status().as_u16() == 401 {
                if headers.login
                    && crate::oauth::is_invalid_token(response.status(), response.headers())
                {
                    return Err(crate::oauth::expired_login_error());
                }
                return Err(crate::oauth::not_logged_in(
                    "Not logged in, or the key was revoked.",
                ));
            }
            Err(format!(
                "the SVM answered HTTP {}; run si svm ls",
                response.status().as_u16()
            )
            .into())
        }
        Err(error) => Err(format!("cannot reach {}: {error}", host(url)?).into()),
    }
}

fn connect_cached(
    url: &str,
    connection: &Connection,
) -> Result<(
    crate::oauth::AuthHeaders,
    std::result::Result<Socket, tungstenite::Error>,
)> {
    let mut headers =
        crate::oauth::auth_headers(&connection.client, connection.request_resource().as_deref())?;
    let mut refreshed = false;
    loop {
        let result = connect(url, &headers);
        if !refreshed
            && let Err(tungstenite::Error::Http(response)) = &result
            && crate::oauth::is_invalid_token(response.status(), response.headers())
            && headers.invalidate()?
        {
            refreshed = true;
            headers = crate::oauth::auth_headers(
                &connection.client,
                connection.request_resource().as_deref(),
            )?;
            continue;
        }
        return Ok((headers, result));
    }
}

fn host(url: &str) -> Result<String> {
    match url::Url::parse(url)?.host_str() {
        Some(host) => Ok(host.into()),
        None => Err("the terminal URL names no host".into()),
    }
}

fn connect(
    url: &str,
    headers: &crate::oauth::AuthHeaders,
) -> std::result::Result<Socket, tungstenite::Error> {
    let mut request = url.into_client_request()?;
    request
        .headers_mut()
        .insert("user-agent", crate::client::user_agent().parse()?);
    request
        .headers_mut()
        .insert("authorization", headers.authorization.parse()?);
    if let Some(value) = crate::timing::diag()
        .map_err(|error| tungstenite::Error::Io(io::Error::other(error.to_string())))?
    {
        request.headers_mut().insert("x-si-diag", value.parse()?);
    }
    let target = url::Url::parse(url).map_err(|error| {
        tungstenite::Error::Io(io::Error::new(io::ErrorKind::InvalidInput, error))
    })?;
    let host = target.host_str().map(str::to_owned);
    let started = crate::timing::started();
    let tcp = connect_timeout(&target)?;
    let tls_started = Instant::now();
    let stream = if target.scheme() == "wss" {
        let domain = target.host_str().ok_or_else(|| {
            tungstenite::Error::Io(io::Error::new(
                io::ErrorKind::InvalidInput,
                "the terminal URL names no host",
            ))
        })?;
        let domain = domain
            .strip_prefix('[')
            .and_then(|value| value.strip_suffix(']'))
            .unwrap_or(domain);
        MaybeTlsStream::Rustls(tls_stream(tcp, domain)?)
    } else {
        MaybeTlsStream::Plain(tcp)
    };
    let tls_ms = crate::timing::millis(tls_started.elapsed());
    if let Some(started) = started {
        crate::timing::emit(
            "connect",
            host.as_deref(),
            started,
            json!({ "tls_ms": tls_ms }),
        );
    }
    let websocket_started = crate::timing::started();
    let result = tungstenite::client::client_with_config(request, stream, None)
        .map(|(socket, _)| socket)
        .map_err(|error| match error {
            tungstenite::HandshakeError::Failure(error) => error,
            tungstenite::HandshakeError::Interrupted(_) => {
                tungstenite::Error::Io(io::Error::other("the terminal handshake was interrupted"))
            }
        });
    if let Some(websocket_started) = websocket_started {
        crate::timing::emit("websocket", host.as_deref(), websocket_started, json!({}));
    }
    result
}

fn tls_config() -> std::result::Result<Arc<rustls::ClientConfig>, String> {
    static CONFIG: OnceLock<std::result::Result<Arc<rustls::ClientConfig>, String>> =
        OnceLock::new();
    CONFIG
        .get_or_init(|| {
            use rustls_platform_verifier::BuilderVerifierExt;
            let config = rustls::ClientConfig::builder()
                .with_platform_verifier()
                .map_err(|error| error.to_string())?
                .with_no_client_auth();
            Ok(Arc::new(config))
        })
        .clone()
}

fn tls_stream(
    tcp: TcpStream,
    domain: &str,
) -> std::result::Result<rustls::StreamOwned<rustls::ClientConnection, TcpStream>, tungstenite::Error>
{
    let config = tls_config()
        .map_err(|error| tungstenite::Error::Io(io::Error::new(io::ErrorKind::NotFound, error)))?;
    let server_name = rustls::pki_types::ServerName::try_from(domain.to_owned())
        .map_err(|_| tungstenite::Error::Tls(tungstenite::error::TlsError::InvalidDnsName))?;
    let connection = rustls::ClientConnection::new(config, server_name)
        .map_err(tungstenite::error::TlsError::from)?;
    let mut stream = rustls::StreamOwned::new(connection, tcp);
    while stream.conn.is_handshaking() {
        stream.conn.complete_io(&mut stream.sock)?;
    }
    Ok(stream)
}

// The connect call of tungstenite blocks without a deadline, so a blocked connect must time out to
// honour Ctrl+C during a reconnect attempt.
fn connect_timeout(target: &url::Url) -> std::result::Result<TcpStream, tungstenite::Error> {
    let mut failure = None;
    for address in target.socket_addrs(|| None)? {
        match TcpStream::connect_timeout(&address, Duration::from_secs(5)) {
            Ok(stream) => {
                stream.set_nodelay(true)?;
                // The timeout above bounds only the connect; a silent endpoint must not hold the
                // upgrade handshake (and Ctrl+C) past the same deadline.
                stream.set_read_timeout(Some(Duration::from_secs(5)))?;
                stream.set_write_timeout(Some(Duration::from_secs(5)))?;
                return Ok(stream);
            }
            Err(error) => failure = Some(error),
        }
    }
    Err(failure
        .unwrap_or_else(|| {
            io::Error::new(io::ErrorKind::NotFound, "the terminal host has no address")
        })
        .into())
}

fn set_timeouts(socket: &mut Socket) -> Result<()> {
    let stream = match socket.get_mut() {
        MaybeTlsStream::Plain(stream) => stream,
        MaybeTlsStream::Rustls(stream) => &mut stream.sock,
        _ => return Err("unsupported terminal TLS transport".into()),
    };
    stream.set_read_timeout(Some(Duration::from_millis(50)))?;
    stream.set_write_timeout(Some(Duration::from_secs(5)))?;
    Ok(())
}

enum Wait {
    Elapsed,
    Interrupted,
    Stopped,
    Expired,
}

fn wait(
    seconds: u64,
    dropped: Instant,
    limit: Duration,
    receiver: &Receiver<io::Result<Vec<u8>>>,
    stopped: &AtomicBool,
    pending: &mut Vec<u8>,
) -> Result<Wait> {
    // The countdown follows the clock: a sleep can overrun on a busy machine.
    let started = Instant::now();
    let total = Duration::from_secs(seconds);
    let mut shown = 0;
    loop {
        let left = total.saturating_sub(started.elapsed());
        if left.is_zero() {
            return Ok(Wait::Elapsed);
        }
        let remaining = left.as_millis().div_ceil(1000);
        if remaining != shown {
            shown = remaining;
            status(&format!(
                "connection lost, reconnecting in {remaining} s (Ctrl+C to quit)"
            ))?;
        }
        if stopped.load(Ordering::Relaxed) {
            return Ok(Wait::Stopped);
        }
        if interrupted(receiver, pending)? {
            return Ok(Wait::Interrupted);
        }
        if dropped.elapsed() >= limit {
            return Ok(Wait::Expired);
        }
        std::thread::sleep(Duration::from_millis(50));
    }
}

// Input received while the connection is down is discarded; Ctrl+C and Ctrl+D quit the command, also when the
// terminal sends Ctrl+C in the kitty keyboard protocol (a full-screen TUI may leave it on when its socket ends).
fn interrupted(receiver: &Receiver<io::Result<Vec<u8>>>, pending: &mut Vec<u8>) -> Result<bool> {
    while let Ok(input) = receiver.try_recv() {
        let input = input?;
        if input.iter().any(|byte| matches!(*byte, 0x03 | 0x04)) {
            return Ok(true);
        }
        pending.extend_from_slice(&input);
        if kitty_ctrl_c(pending) {
            return Ok(true);
        }
        // A key sequence is at most a few bytes: keep enough of the tail to complete one that a read split.
        let extra = pending.len().saturating_sub(16);
        pending.drain(..extra);
    }
    Ok(false)
}

/// Whether `bytes` contains the kitty keyboard encoding of Ctrl+C: `ESC [ 99 ; <modifiers>[:<event>] u` with the
/// ctrl bit set. A terminal with the kitty flags on sends Ctrl+C this way instead of byte 0x03.
fn kitty_ctrl_c(bytes: &[u8]) -> bool {
    const PREFIX: &[u8] = b"\x1b[99;";
    let mut offset = 0;
    while let Some(found) = bytes.get(offset..).and_then(|tail| {
        tail.windows(PREFIX.len())
            .position(|window| window == PREFIX)
    }) {
        let start = offset + found + PREFIX.len();
        let Some(rest) = bytes.get(start..) else {
            break;
        };
        // The modifiers end at `u`; a second escape before it is another report, not this key.
        let end = rest
            .iter()
            .position(|byte| matches!(*byte, b'u' | 0x1b))
            .unwrap_or(rest.len());
        let field = rest
            .get(..end)
            .unwrap_or_default()
            .split(|byte| *byte == b':')
            .next()
            .unwrap_or_default();
        let modifiers = std::str::from_utf8(field)
            .ok()
            .and_then(|digits| digits.parse::<u32>().ok())
            .and_then(|modifiers| modifiers.checked_sub(1));
        if rest.get(end) == Some(&b'u') && modifiers.is_some_and(|modifiers| modifiers & 4 != 0) {
            return true;
        }
        offset = start;
    }
    false
}

fn reconnect_limit() -> Result<u64> {
    if cfg!(debug_assertions) {
        Ok(environment()?.si_test_reconnect_give_up_s.unwrap_or(60))
    } else {
        Ok(60)
    }
}

// The server pings every 30 s; a connection silent for 75 s is dead even if TCP has not noticed.
fn liveness_limit() -> Result<u64> {
    if cfg!(debug_assertions) {
        Ok(environment()?.si_test_liveness_s.unwrap_or(75))
    } else {
        Ok(75)
    }
}

// A presence frame holds an auto SVM awake for the server's presence window; 30 s refreshes it well inside that window.
fn presence_period() -> Result<u64> {
    if cfg!(debug_assertions) {
        Ok(environment()?.si_test_presence_s.unwrap_or(30))
    } else {
        Ok(30)
    }
}

#[cfg(test)]
mod tests {
    use super::{kitty_ctrl_c, tls_config};

    #[test]
    fn tls_config_is_built_once_per_process() {
        let first = tls_config();
        let second = tls_config();
        match (first, second) {
            (Ok(first), Ok(second)) => assert!(std::sync::Arc::ptr_eq(&first, &second)),
            (Err(first), Err(second)) => assert_eq!(first, second),
            _ => panic!("tls config changed between calls"),
        }
    }

    #[test]
    fn a_kitty_ctrl_c_is_an_interrupt() {
        assert!(kitty_ctrl_c(b"\x1b[99;5u"));
        assert!(kitty_ctrl_c(b"\x1b[99;6u"));
        assert!(kitty_ctrl_c(b"\x1b[99;5:1u"));
        assert!(kitty_ctrl_c(b"typed text \x1b[<35;10;20M\x1b[99;5u"));
        assert!(!kitty_ctrl_c(b"\x1b[99;"));
        assert!(!kitty_ctrl_c(b"\x1b[100;5u"));
        assert!(!kitty_ctrl_c(b"\x1b[99;2u"));
        assert!(!kitty_ctrl_c(b"\x1b[99;5M"));
        assert!(!kitty_ctrl_c(b"abc"));
    }
}
