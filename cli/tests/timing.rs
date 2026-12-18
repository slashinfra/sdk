#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{FakeServer, Reply, Result, discovery, now_seconds};
use process::run_si;

use serde_json::{Value, json};
use std::path::Path;

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";

fn ready_config(directory: &Path) -> Result<()> {
    std::fs::write(
        directory.join("latest.json"),
        json!({ "checked_at": now_seconds(), "version": "0.0.0" }).to_string(),
    )?;
    Ok(())
}

fn fake_api() -> FakeServer {
    FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        let path = req.path.split('?').next().unwrap_or(req.path.as_str());
        match (req.method.as_str(), path) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => Reply::json(
                200,
                json!({"svms": [{"id": "aaaaaaaaaa", "name": "web", "state": "running", "created_ms": 0}], "next_cursor": null}),
            )
            .with_header("Server-Timing", "x;dur=1")
            .with_header("x-si-wake", "disk"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    })
}

#[test]
fn timing_emits_phases_request_and_exit_and_leaves_stdout_unchanged() -> Result<()> {
    let directory = tempfile::tempdir()?;
    ready_config(directory.path())?;
    let server = fake_api();
    let timed = run_si(
        directory.path(),
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY), ("SI_TIMING", "1")],
    )?;
    assert_eq!(
        timed.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&timed.stderr)
    );
    let plain = run_si(
        directory.path(),
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(plain.status.code(), Some(0));
    assert_eq!(timed.stdout, plain.stdout);
    assert_ne!(timed.stdout, Vec::<u8>::new());

    let stderr = String::from_utf8(timed.stderr)?;
    let events: Vec<Value> = stderr
        .lines()
        .map(serde_json::from_str)
        .collect::<std::result::Result<_, _>>()?;
    assert!(events.iter().all(|event| event["si_timing"].is_string()));
    assert!(events.iter().all(|event| event.get("host").is_some()));
    assert!(events.iter().all(|event| event["start_ms"].is_number()));
    assert!(events.iter().all(|event| event["ms"].is_number()));

    let request = events
        .iter()
        .find(|event| {
            event["si_timing"] == "request" && event["method"] == "GET" && event["path"] == "/svms"
        })
        .ok_or("no GET /svms request event")?;
    assert_eq!(request["status"], 200);
    assert_eq!(request["server_timing"], "x;dur=1");
    assert_eq!(request["wake"], "disk");
    assert!(request["headers_ms"].as_f64().is_some_and(|ms| ms >= 0.0));
    assert!(request["body_ms"].as_f64().is_some_and(|ms| ms >= 0.0));
    assert!(events.iter().any(|event| {
        event["si_timing"] == "request"
            && event["method"] == "POST"
            && event["path"] == "/oauth2/token"
    }));
    assert!(
        events.iter().any(|event| {
            event["si_timing"] == "token" && event["grant"] == "client_credentials"
        })
    );
    assert!(
        events
            .iter()
            .any(|event| { event["si_timing"] == "discovery" && event["host"] == "127.0.0.1" })
    );
    assert!(
        events
            .iter()
            .any(|event| { event["si_timing"] == "connect" && event["host"] == "127.0.0.1" })
    );
    assert!(events.iter().any(|event| event["si_timing"] == "config"));
    let exit = events.last().ok_or("no timing events")?;
    assert_eq!(exit["si_timing"], "exit");
    assert_eq!(exit["code"], 0);
    assert!(exit["ms"].as_f64().is_some_and(|ms| ms >= 0.0));

    let untimed = String::from_utf8(plain.stderr)?;
    assert!(!untimed.contains("si_timing"), "{untimed}");
    server.assert_clean();
    Ok(())
}

#[test]
fn cached_api_key_token_emits_cached_grant_and_local_resolve() -> Result<()> {
    let directory = tempfile::tempdir()?;
    ready_config(directory.path())?;
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        let path = req.path.split('?').next().unwrap_or(req.path.as_str());
        match (req.method.as_str(), path) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                let token =
                    if form.get("grant_type").map(String::as_str) == Some("client_credentials") {
                        "key-token"
                    } else {
                        "key-svm-token"
                    };
                Reply::json(
                    200,
                    json!({"access_token": token, "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("POST", "/usr/bin/env") => Reply::empty(200).with_header("x-exit-code", "0"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let envs = [
        ("SI_API_KEY", KEY),
        ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
    ];
    let first = run_si(
        directory.path(),
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(first.status.code(), Some(0));
    let timed = run_si(
        directory.path(),
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &[
            ("SI_API_KEY", KEY),
            ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
            ("SI_TIMING", "1"),
        ],
    )?;
    assert_eq!(
        timed.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&timed.stderr)
    );
    let events: Vec<Value> = String::from_utf8(timed.stderr)?
        .lines()
        .map(serde_json::from_str)
        .collect::<std::result::Result<_, _>>()?;
    assert!(
        events
            .iter()
            .any(|event| { event["si_timing"] == "resolve" && event["source"] == "local" })
    );
    assert!(
        events
            .iter()
            .any(|event| { event["si_timing"] == "token" && event["grant"] == "cached" })
    );
    assert!(
        !events.iter().any(|event| event["si_timing"] == "discovery"),
        "{events:?}"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn diag_header_reaches_every_api_auth_and_machine_request() -> Result<()> {
    let directory = tempfile::tempdir()?;
    ready_config(directory.path())?;
    let server = FakeServer::start(|req, base, problems| {
        if req.header("x-si-diag") != Some("abc") {
            problems.push(format!(
                "missing diag header on {} {}",
                req.method, req.path
            ));
        }
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        let path = req.path.split('?').next().unwrap_or(req.path.as_str());
        match (req.method.as_str(), path) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => Reply::json(200, json!({"svms": [], "next_cursor": null})),
            _ => Reply::empty(404),
        }
    });
    let output = run_si(
        directory.path(),
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY), ("SI_DIAG", "abc")],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let requests = server.requests();
    assert!(!requests.is_empty());
    assert!(
        requests
            .iter()
            .all(|request| request.header("x-si-diag") == Some("abc"))
    );
    server.assert_clean();
    Ok(())
}
