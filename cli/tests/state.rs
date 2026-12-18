#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, TEST_LOGIN_ID, cache_path, credentials_path, credentials_with_login,
    discovery, now_seconds, parse_json, rfc3339, si_command, write_cache, write_credentials,
};
use process::run_si;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::os::unix::fs::PermissionsExt;
use std::process::Stdio;
use std::sync::{
    Arc,
    atomic::{AtomicUsize, Ordering},
};

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";

fn sha256_hex(value: &str) -> String {
    let digest = Sha256::digest(value.as_bytes());
    let mut hex = String::with_capacity(digest.len() * 2);
    for byte in digest {
        for nibble in [byte >> 4, byte & 0x0f] {
            hex.push(char::from_digit(u32::from(nibble), 16).unwrap_or('0'));
        }
    }
    hex
}

fn key_entry(base: &str) -> String {
    format!("{base}|key:{}", sha256_hex("key_abcdefghijklmnopqrst"))
}

#[test]
fn twenty_parallel_writers_lose_nothing() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        let path = req.path.split('?').next().unwrap_or(req.path.as_str());
        match (req.method.as_str(), path) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", path) if path.starts_with("/svms/") => {
                let name = path.trim_start_matches("/svms/");
                let index = name.trim_start_matches("name-").parse::<u32>().unwrap_or(0);
                let id = format!("{index:010x}");
                Reply::json(
                    200,
                    json!({"id": id, "name": name, "url": format!("https://{id}.slashinfra.dev/bin/bash")}),
                )
            }
            ("POST", "/usr/bin/env") => Reply::empty(200).with_header("x-exit-code", "0"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut children = Vec::new();
    for index in 0..20 {
        let name = format!("name-{index}");
        let mut command = si_command(directory, &server.base);
        command
            .args(["svm", "exec", &name, "--", "true"])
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
    let cache: Value = parse_json(&std::fs::read(cache_path(directory))?);
    let names = cache["entries"][key_entry(&server.base)]["names"]
        .as_object()
        .ok_or("no names map in cache")?;
    assert_eq!(names.len(), 20, "{cache}");
    for index in 0..20 {
        assert_eq!(
            names[&format!("|name-{index}")]["id"],
            json!(format!("{index:010x}"))
        );
    }
    server.assert_clean();
    Ok(())
}

#[test]
fn a_login_token_of_origin_a_is_never_sent_to_origin_b() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let origin_a = FakeServer::start(|_req, _base, problems| {
        problems.push("origin A must not receive a request".into());
        Reply::empty(500)
    });
    let origin_b = FakeServer::start(|_req, _base, problems| {
        problems.push("origin B must not receive origin A's login token".into());
        Reply::empty(500)
    });
    credentials_with_login(
        directory,
        &origin_a.base,
        "access-a",
        now_seconds() + 600,
        "refresh-a",
    );
    let output = run_si(
        directory,
        &origin_b.base,
        &["--json", "svm", "ls"],
        &[("SI_TEST_SVM_IDENTITY_PATH", "/nonexistent/si-identity")],
    )?;
    assert_eq!(output.status.code(), Some(3));
    let refusal = parse_json(&output.stderr);
    assert_eq!(refusal["error"], "Not logged in.");
    assert_eq!(refusal["code"], "unauthorized");
    assert_eq!(refusal["next"], "si login");
    assert!(origin_a.requests().is_empty());
    assert!(origin_b.requests().is_empty());
    origin_a.assert_clean();
    origin_b.assert_clean();
    Ok(())
}

#[test]
fn api_key_tokens_are_kept_per_origin() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server_a = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "token-a", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => {
                if req.header("authorization") != Some("Bearer token-a") {
                    problems.push(format!("origin A auth: {:?}", req.header("authorization")));
                }
                Reply::json(200, json!({"svms": [], "next_cursor": null}))
            }
            _ => Reply::empty(404),
        }
    });
    let server_b = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "token-b", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => {
                if req.header("authorization") != Some("Bearer token-b") {
                    problems.push(format!("origin B auth: {:?}", req.header("authorization")));
                }
                Reply::json(200, json!({"svms": [], "next_cursor": null}))
            }
            _ => Reply::empty(404),
        }
    });
    let first = run_si(
        directory,
        &server_a.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(first.status.code(), Some(0));
    let second = run_si(
        directory,
        &server_b.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    server_a.assert_clean();
    server_b.assert_clean();
    Ok(())
}

#[test]
fn a_corrupt_cache_is_empty_and_the_legacy_cache_is_deleted() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    std::fs::write(cache_path(directory), "not json")?;
    std::fs::write(directory.join("key-tokens.json"), "{}")?;
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => Reply::json(200, json!({"svms": [], "next_cursor": null})),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let output = run_si(
        directory,
        &server.base,
        &["--json", "svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert!(!directory.join("key-tokens.json").exists());
    let cache: Value = parse_json(&std::fs::read(cache_path(directory))?);
    assert_eq!(
        cache["entries"][key_entry(&server.base)]["api_token"]["access_token"],
        "key-token"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_revoked_login_retries_once_and_reports_the_expired_login() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("GET", "/whoami") => {
                Reply::empty(401).with_header("WWW-Authenticate", "Bearer error=\"invalid_token\"")
            }
            ("POST", "/oauth2/token") => Reply::json(400, json!({"error": "invalid_grant"})),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    credentials_with_login(
        directory,
        &server.base,
        "access-old",
        now_seconds() + 600,
        "refresh-old",
    );
    let output = run_si(directory, &server.base, &["whoami"], &[])?;
    assert_eq!(output.status.code(), Some(3));
    assert_eq!(
        String::from_utf8(output.stderr)?,
        "error: The login expired. (unauthorized)\n  fix: run si login, or set SI_API_KEY\n  next: si login\n  docs: https://slashinfra.com/docs/reference/errors.md#unauthorized\n"
    );
    let requests = server.requests();
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/whoami")
            .count(),
        1
    );
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/oauth2/token")
            .count(),
        1
    );
    let cache: Value = parse_json(&std::fs::read(cache_path(directory))?);
    assert!(
        cache["entries"][format!("{}|login:{TEST_LOGIN_ID}", server.base)]
            .get("api_token")
            .is_none(),
        "{cache}"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_login_invalid_token_is_dropped_and_retried_once_after_refresh() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let calls = Arc::new(AtomicUsize::new(0));
    let calls_handler = Arc::clone(&calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({
                    "access_token": "access-new",
                    "token_type": "Bearer",
                    "expires_in": 900,
                    "refresh_token": "refresh-new",
                }),
            ),
            ("GET", "/whoami") => {
                if req.header("authorization") == Some("Bearer access-old") {
                    return Reply::empty(401)
                        .with_header("WWW-Authenticate", "Bearer error=\"invalid_token\"");
                }
                if req.header("authorization") != Some("Bearer access-new") {
                    problems.push(format!(
                        "whoami authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                calls_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({"org": "acme", "org_name": "Acme", "email": "ana@example.com", "role": "owner"}),
                )
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    credentials_with_login(
        directory,
        &server.base,
        "access-old",
        now_seconds() + 600,
        "refresh-old",
    );
    let output = run_si(directory, &server.base, &["whoami"], &[])?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    let requests = server.requests();
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/whoami")
            .count(),
        2
    );
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/oauth2/token")
            .count(),
        1
    );
    let saved: Value = parse_json(&std::fs::read(credentials_path(directory))?);
    assert_eq!(saved["refresh_token"], "refresh-new");
    let cache: Value = parse_json(&std::fs::read(cache_path(directory))?);
    assert_eq!(
        cache["entries"][format!("{}|login:{TEST_LOGIN_ID}", server.base)]["api_token"]["access_token"],
        "access-new"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn names_saved_more_than_a_day_ago_are_still_used() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms/web") => {
                problems.push("an old name entry must not be looked up".into());
                Reply::json(
                    200,
                    json!({"id": "bbbbbbbbbb", "name": "web", "url": "https://bbbbbbbbbb.slashinfra.dev/bin/bash"}),
                )
            }
            ("POST", "/usr/bin/env") => Reply::empty(200).with_header("x-exit-code", "0"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut entries = serde_json::Map::new();
    entries.insert(
        key_entry(&server.base),
        json!({
            "host_template": "{id}.slashinfra.dev",
            "names": {
                "|web": {
                    "id": "aaaaaaaaaa",
                    "saved_at": rfc3339(now_seconds() - 25 * 60 * 60),
                }
            }
        }),
    );
    write_cache(directory, &json!({"entries": entries}));
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "web", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.method == "GET" && request.path == "/svms/web")
            .count(),
        0
    );
    let cache: Value = parse_json(&std::fs::read(cache_path(directory))?);
    let names = cache["entries"][key_entry(&server.base)]["names"]
        .as_object()
        .ok_or("no names map")?;
    assert_eq!(names.len(), 1, "{cache}");
    assert_eq!(names["|web"]["id"], "aaaaaaaaaa");
    server.assert_clean();
    Ok(())
}

#[test]
fn a_second_process_inside_an_svm_makes_no_auth_request() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path().join("config");
    let identity = home.path().join("si-identity");
    let log = home.path().join("audiences.txt");
    let script = format!(
        "#!/bin/sh\nprintf '%s\\n' \"$2\" >> \"{}\"\nprintf 'workload-assertion'\n",
        log.display()
    );
    std::fs::write(&identity, script)?;
    std::fs::set_permissions(&identity, std::fs::Permissions::from_mode(0o755))?;
    let token_requests = Arc::new(AtomicUsize::new(0));
    let token_handler = Arc::clone(&token_requests);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => {
                token_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({"access_token": "workload-token", "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("GET", "/whoami") => {
                if req.header("authorization") != Some("Bearer workload-token") {
                    problems.push(format!("workload auth: {:?}", req.header("authorization")));
                }
                Reply::json(
                    200,
                    json!({"svm": {"id": "aaaaaaaaaa", "name": "build-1", "project": "p", "labels": {}}}),
                )
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let identity_env = identity.to_string_lossy().into_owned();
    let envs = [("SI_TEST_SVM_IDENTITY_PATH", identity_env.as_str())];
    let first = run_si(&directory, &server.base, &["whoami", "--json"], &envs)?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    assert_eq!(token_requests.load(Ordering::SeqCst), 1);
    let before = server.requests().len();
    let second = run_si(&directory, &server.base, &["whoami", "--json"], &envs)?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(token_requests.load(Ordering::SeqCst), 1);
    let requests = server.requests();
    let new_requests = &requests[before..];
    assert!(
        new_requests.iter().all(|request| request.path == "/whoami"),
        "second process made auth requests: {:?}",
        new_requests
            .iter()
            .map(|request| &request.path)
            .collect::<Vec<_>>()
    );
    assert_eq!(
        std::fs::read_to_string(&log)?.lines().count(),
        1,
        "the identity program must not run again"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_corrupt_config_is_an_error_that_names_the_file() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let path = directory.join("config.json");
    std::fs::write(&path, "not json")?;
    let server = FakeServer::start(|_req, _base, problems| {
        problems.push("a corrupt config must fail before any request".into());
        Reply::empty(500)
    });
    let output = run_si(directory, &server.base, &["whoami"], &[("SI_API_KEY", KEY)])?;
    assert_eq!(output.status.code(), Some(1));
    let stderr = String::from_utf8(output.stderr)?;
    assert!(
        stderr.contains(&format!(
            "config file {} is not valid JSON; run si login",
            path.display()
        )),
        "{stderr}"
    );
    assert!(server.requests().is_empty());
    server.assert_clean();
    Ok(())
}

#[test]
fn old_config_fields_and_missing_api_url_credentials_are_ignored() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(|req, base, _problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
            ),
            ("GET", "/svms") => Reply::json(200, json!({"svms": [], "next_cursor": null})),
            _ => Reply::empty(404),
        }
    });
    std::fs::write(
        directory.join("config.json"),
        json!({
            "api_url": server.base,
            "svm_host_template": {"old": "{id}.test"},
            "svm_names": {"old": "aaaaaaaaaa"},
        })
        .to_string(),
    )?;
    let output = run_si(
        directory,
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(output.status.code(), Some(0));
    run_si(
        directory,
        &server.base,
        &["svm", "default", "aaaaaaaaaa"],
        &[("SI_API_KEY", KEY)],
    )?;
    let config: Value = parse_json(&std::fs::read(directory.join("config.json"))?);
    assert_eq!(config["default_svm"], "aaaaaaaaaa");
    assert!(config.get("svm_host_template").is_none(), "{config}");
    assert!(config.get("svm_names").is_none(), "{config}");

    // A credentials file without api_url is no login.
    write_credentials(
        directory,
        &json!({
            "refresh_token": "refresh-old",
            "email": "ana@example.com",
        }),
    );
    let old = run_si(
        directory,
        &server.base,
        &["--json", "svm", "ls"],
        &[("SI_TEST_SVM_IDENTITY_PATH", "/nonexistent/si-identity")],
    )?;
    assert_eq!(old.status.code(), Some(3));
    let refusal = parse_json(&old.stderr);
    assert_eq!(refusal["error"], "Not logged in.");
    assert_eq!(refusal["code"], "unauthorized");
    assert_eq!(refusal["next"], "si login");
    Ok(())
}
