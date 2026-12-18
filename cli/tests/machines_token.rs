#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, cache_path, discovery, parse_json, si_command, write_cache,
};
use process::run_si;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::process::Stdio;
use std::sync::{
    Arc,
    atomic::{AtomicUsize, Ordering},
};

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";
const MACHINES: &str = "https://slashinfra.dev";

fn key_hash() -> String {
    let digest = Sha256::digest(b"key_abcdefghijklmnopqrst");
    let mut hex = String::with_capacity(digest.len() * 2);
    for byte in digest {
        for nibble in [byte >> 4, byte & 0x0f] {
            hex.push(char::from_digit(u32::from(nibble), 16).unwrap_or('0'));
        }
    }
    hex
}

fn entry_key(base: &str) -> String {
    format!("{base}|key:{}", key_hash())
}

fn write_template_cache(directory: &std::path::Path, base: &str) {
    let mut entries = serde_json::Map::new();
    entries.insert(
        entry_key(base),
        json!({"host_template": "{id}.slashinfra.dev"}),
    );
    write_cache(directory, &json!({"entries": entries}));
}

#[test]
fn first_exec_on_a_second_svm_makes_no_auth_request() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let tokens = Arc::new(AtomicUsize::new(0));
    let tokens_handler = Arc::clone(&tokens);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("grant_type").map(String::as_str) != Some("client_credentials")
                    || form.get("resource").map(String::as_str) != Some(MACHINES)
                {
                    problems.push(format!("token form: {form:?}"));
                }
                tokens_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({"access_token": "machines-token", "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!("machine auth: {:?}", req.header("authorization")));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    write_template_cache(directory, &server.base);
    let envs = [
        ("SI_API_KEY", KEY),
        ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
    ];
    let first = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(first.status.code(), Some(0));
    assert_eq!(tokens.load(Ordering::SeqCst), 1);
    let before = server.requests().len();
    let second = run_si(
        directory,
        &server.base,
        &["svm", "exec", "bbbbbbbbbb", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(tokens.load(Ordering::SeqCst), 1);
    let requests = server.requests();
    assert!(
        requests[before..].iter().all(|request| {
            request.method == "POST" && request.path.split('?').next() == Some("/usr/bin/env")
        }),
        "second SVM made auth requests: {:?}",
        requests[before..]
            .iter()
            .map(|request| &request.path)
            .collect::<Vec<_>>()
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn twenty_parallel_first_execs_make_one_auth_request() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let tokens = Arc::new(AtomicUsize::new(0));
    let tokens_handler = Arc::clone(&tokens);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("resource").map(String::as_str) != Some(MACHINES) {
                    problems.push(format!("token resource: {form:?}"));
                }
                tokens_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({"access_token": "machines-token", "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!("machine auth: {:?}", req.header("authorization")));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    write_template_cache(directory, &server.base);
    let mut children = Vec::new();
    for index in 0..20 {
        let id = format!("{index:010x}");
        let mut command = si_command(directory, &server.base);
        command
            .args(["svm", "exec", &id, "--", "true"])
            .env("SI_API_KEY", KEY)
            .env("SI_TEST_SVM_ORIGIN", &server.base)
            .stdout(Stdio::null())
            .stderr(Stdio::piped());
        children.push(command.spawn()?);
    }
    for child in children {
        let output = child.wait_with_output()?;
        assert_eq!(
            output.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
    assert_eq!(tokens.load(Ordering::SeqCst), 1);
    let discovery_requests = server
        .requests()
        .iter()
        .filter(|request| request.path.starts_with("/.well-known/"))
        .count();
    assert_eq!(discovery_requests, 2);
    server.assert_clean();
    Ok(())
}

#[test]
fn a_port_host_does_not_get_the_machines_token() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let port_origin = "https://3000-aaaaaaaaaa.slashinfra.dev";
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("grant_type").map(String::as_str) {
                    Some("client_credentials") => {
                        if form.get("resource").map(String::as_str) == Some(MACHINES) {
                            problems.push("a port host must not ask for the machines token".into());
                        }
                        Reply::json(
                            200,
                            json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
                        if form.get("resource").map(String::as_str) != Some(port_origin) {
                            problems.push(format!("port exchange form: {form:?}"));
                        }
                        Reply::json(
                            200,
                            json!({"access_token": "port-token", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    _ => Reply::empty(400),
                }
            }
            ("GET", "/svms/aaaaaaaaaa") => Reply::json(
                200,
                json!({"id": "aaaaaaaaaa", "name": "web", "url": format!("{port_origin}/bin/bash")}),
            ),
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer port-token") {
                    problems.push(format!("machine auth: {:?}", req.header("authorization")));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut entries = serde_json::Map::new();
    entries.insert(
        entry_key(&server.base),
        json!({"host_template": "3000-{id}.slashinfra.dev"}),
    );
    write_cache(directory, &json!({"entries": entries}));
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn login_fetches_the_machines_token_when_a_host_template_is_known() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/device/code") => Reply::json(
                200,
                json!({
                    "device_code": "device-secret",
                    "user_code": "ABCD-EFGH",
                    "verification_uri_complete": "https://console.slashinfra.com/device?user_code=ABCD-EFGH",
                    "expires_in": 1800,
                    "interval": 1,
                }),
            ),
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("grant_type").map(String::as_str) {
                    Some("urn:ietf:params:oauth:grant-type:device_code") => Reply::json(
                        200,
                        json!({
                            "access_token": "login-access",
                            "token_type": "Bearer",
                            "expires_in": 900,
                            "refresh_token": "login-refresh",
                        }),
                    ),
                    Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
                        if form.get("resource").map(String::as_str) != Some(MACHINES) {
                            problems.push(format!("login machines exchange: {form:?}"));
                        }
                        Reply::json(
                            200,
                            json!({"access_token": "login-machines", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    other => {
                        problems.push(format!("unexpected token grant: {other:?}"));
                        Reply::empty(400)
                    }
                }
            }
            ("GET", "/whoami") => Reply::json(
                200,
                json!({"org": "acme", "org_name": "Acme", "email": "ana@example.com", "role": "owner"}),
            ),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut entries = serde_json::Map::new();
    entries.insert(
        entry_key(&server.base),
        json!({"host_template": "{id}.slashinfra.dev"}),
    );
    write_cache(directory, &json!({"entries": entries}));
    let pending = run_si(
        directory,
        &server.base,
        &["--json", "login"],
        &[("SI_TEST_LOGIN_POLL_MS", "20")],
    )?;
    // The device answer arrives on the first poll: this run completes.
    assert!(
        matches!(pending.status.code(), Some(0 | 75)),
        "{}",
        String::from_utf8_lossy(&pending.stderr)
    );
    if pending.status.code() == Some(75) {
        let done = run_si(
            directory,
            &server.base,
            &["--json", "login"],
            &[("SI_TEST_LOGIN_POLL_MS", "20")],
        )?;
        assert_eq!(
            done.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&done.stderr)
        );
    }
    let credentials = parse_json(&std::fs::read(directory.join("credentials.json"))?);
    let login_id = credentials["login_id"].as_str().ok_or("login_id")?;
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    assert_eq!(
        cache["entries"][format!("{}|login:{login_id}", server.base)]["machines_token"]["access_token"],
        "login-machines"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_failed_login_machines_token_does_not_fail_the_login() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/device/code") => Reply::json(
                200,
                json!({
                    "device_code": "device-secret",
                    "user_code": "ABCD-EFGH",
                    "verification_uri_complete": "https://console.slashinfra.com/device?user_code=ABCD-EFGH",
                    "expires_in": 1800,
                    "interval": 1,
                }),
            ),
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("grant_type").map(String::as_str) {
                    Some("urn:ietf:params:oauth:grant-type:device_code") => Reply::json(
                        200,
                        json!({
                            "access_token": "login-access",
                            "token_type": "Bearer",
                            "expires_in": 900,
                            "refresh_token": "login-refresh",
                        }),
                    ),
                    Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
                        Reply::json(400, json!({"error": "invalid_request"}))
                    }
                    other => {
                        problems.push(format!("unexpected token grant: {other:?}"));
                        Reply::empty(400)
                    }
                }
            }
            ("GET", "/whoami") => Reply::json(
                200,
                json!({"org": "acme", "org_name": "Acme", "email": "ana@example.com", "role": "owner"}),
            ),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut entries = serde_json::Map::new();
    entries.insert(
        entry_key(&server.base),
        json!({"host_template": "{id}.slashinfra.dev"}),
    );
    write_cache(directory, &json!({"entries": entries}));
    let pending = run_si(
        directory,
        &server.base,
        &["--json", "login"],
        &[("SI_TEST_LOGIN_POLL_MS", "20")],
    )?;
    let status = if pending.status.code() == Some(75) {
        run_si(
            directory,
            &server.base,
            &["--json", "login"],
            &[("SI_TEST_LOGIN_POLL_MS", "20")],
        )?
        .status
        .code()
    } else {
        pending.status.code()
    };
    assert_eq!(status, Some(0));
    let credentials = parse_json(&std::fs::read(directory.join("credentials.json"))?);
    let login_id = credentials["login_id"].as_str().ok_or("login_id")?;
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    assert!(
        cache["entries"][format!("{}|login:{login_id}", server.base)]
            .get("machines_token")
            .is_none()
    );
    server.assert_clean();
    Ok(())
}
