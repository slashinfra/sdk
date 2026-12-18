#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, TEST_LOGIN_ID, cache_path, check_bearer, credentials_path,
    credentials_with_login, discovery, now_seconds, parse_json, rfc3339, si_command, write_cache,
    write_credentials,
};
use process::run_si;

use serde_json::json;
use std::os::unix::fs::PermissionsExt;
use std::process::Stdio;
use std::sync::{
    Arc,
    atomic::{AtomicUsize, Ordering},
};
use std::thread;
use std::time::Duration;

const MACHINES: &str = "https://slashinfra.dev";

fn login_key(base: &str, login_id: &str) -> String {
    format!("{base}|login:{login_id}")
}

#[test]
fn refresh_once_below_sixty_seconds_writes_rotated_token_before_use() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let directory_handler = directory.to_path_buf();
    let first_directory = directory_handler.clone();
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!(
                "discovery must not run for a saved login: {}",
                req.path
            ));
            return reply;
        }
        let credentials = credentials_path(&first_directory);
        let cache = cache_path(&first_directory);
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("grant_type").map(String::as_str) != Some("refresh_token")
                    || form.get("refresh_token").map(String::as_str) != Some("refresh-old")
                    || form.get("client_id").map(String::as_str) != Some("si")
                {
                    problems.push(format!("refresh form: {form:?}"));
                }
                Reply::json(
                    200,
                    json!({
                        "access_token": "access-new",
                        "token_type": "Bearer",
                        "expires_in": 900,
                        "refresh_token": "refresh-new",
                    }),
                )
            }
            ("GET", "/whoami") => {
                let saved = parse_json(&std::fs::read(&credentials).unwrap_or_default());
                let cache_value = parse_json(&std::fs::read(&cache).unwrap_or_default());
                let key = login_key(base, saved["login_id"].as_str().unwrap_or(""));
                if saved["refresh_token"] != "refresh-new"
                    || cache_value["entries"][&key]["api_token"]["access_token"] != "access-new"
                {
                    problems.push(format!(
                        "rotated tokens were not written before the request: {saved} {cache_value}"
                    ));
                }
                if req.header("authorization") != Some("Bearer access-new") {
                    problems.push(format!(
                        "authorization after refresh: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"org": "org-1", "org_name": "acme", "email": "ana@example.com", "role": "owner"}),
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
        now_seconds() + 30,
        "refresh-old",
    );
    let output = run_si(directory, &server.base, &["--json", "whoami"], &[])?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let body = parse_json(&output.stdout);
    assert_eq!(body["email"], "ana@example.com");
    let requests = server.requests();
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/oauth2/token")
            .count(),
        1
    );
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/whoami")
            .count(),
        1
    );
    let saved = parse_json(&std::fs::read(credentials_path(directory))?);
    assert!(saved.get("access_token").is_none());
    assert_eq!(saved["refresh_token"], "refresh-new");
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    let key = login_key(&server.base, saved["login_id"].as_str().ok_or("login_id")?);
    assert_eq!(
        cache["entries"][&key]["api_token"]["access_token"],
        "access-new"
    );
    assert_eq!(
        std::fs::metadata(credentials_path(directory))?
            .permissions()
            .mode()
            & 0o777,
        0o600
    );
    let entries: Vec<String> = std::fs::read_dir(directory)?
        .filter_map(std::result::Result::ok)
        .map(|entry| entry.file_name().to_string_lossy().into_owned())
        .collect();
    assert!(
        entries.iter().all(|name| matches!(
            name.as_str(),
            "credentials.json"
                | "credentials.lock"
                | "config.json"
                | "config.lock"
                | "cache.json"
                | "cache.lock"
        )),
        "{entries:?}"
    );
    assert_eq!(
        std::fs::metadata(directory.join("credentials.lock"))?
            .permissions()
            .mode()
            & 0o777,
        0o600
    );
    // A token with more than 60 s left is used without a refresh.
    let fresh_server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        check_bearer(req, problems);
        if (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) == ("GET", "/whoami")
        {
            Reply::json(
                200,
                json!({"org": "org-1", "org_name": "acme", "email": "ana@example.com", "role": "owner"}),
            )
        } else {
            problems.push(format!("unexpected {} {}", req.method, req.path));
            Reply::empty(404)
        }
    });
    credentials_with_login(
        directory,
        &fresh_server.base,
        "access-fresh",
        now_seconds() + 120,
        "refresh-fresh",
    );
    let fresh = run_si(directory, &fresh_server.base, &["whoami"], &[])?;
    assert_eq!(
        fresh.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&fresh.stderr)
    );
    assert!(
        fresh_server
            .requests()
            .iter()
            .all(|request| request.path == "/whoami")
    );
    fresh_server.assert_clean();
    server.assert_clean();
    Ok(())
}

#[test]
fn two_processes_with_an_expired_access_token_both_succeed() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials = credentials_path(directory);
    let refreshes = Arc::new(AtomicUsize::new(0));
    let refreshes_handler = Arc::clone(&refreshes);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("grant_type").map(String::as_str) != Some("refresh_token")
                    || form.get("client_id").map(String::as_str) != Some("si")
                {
                    problems.push(format!("refresh form: {form:?}"));
                }
                refreshes_handler.fetch_add(1, Ordering::SeqCst);
                // Keep the first answer in flight so a second process that read the same
                // credentials file also sends its refresh; the server answers the same pair.
                thread::sleep(Duration::from_millis(500));
                Reply::json(
                    200,
                    json!({
                        "access_token": "access-new",
                        "token_type": "Bearer",
                        "expires_in": 900,
                        "refresh_token": "refresh-new",
                    }),
                )
            }
            ("GET", "/svms") => {
                if req.header("authorization") != Some("Bearer access-new") {
                    problems.push(format!(
                        "svms authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(200, json!({"svms": []}))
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
        now_seconds() - 10,
        "refresh-old",
    );
    let mut first = si_command(directory, &server.base);
    first
        .args(["ls"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut second = si_command(directory, &server.base);
    second
        .args(["ls"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let first = first.spawn()?;
    let second = second.spawn()?;
    let first_output = first.wait_with_output()?;
    let second_output = second.wait_with_output()?;
    assert_eq!(
        first_output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first_output.stderr)
    );
    assert_eq!(
        second_output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second_output.stderr)
    );
    assert!(refreshes.load(Ordering::SeqCst) >= 1);
    let saved = parse_json(&std::fs::read(&credentials)?);
    assert_eq!(saved["refresh_token"], "refresh-new");
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    let key = login_key(&server.base, saved["login_id"].as_str().ok_or("login_id")?);
    assert_eq!(
        cache["entries"][&key]["api_token"]["access_token"],
        "access-new"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_resource_token_write_keeps_a_refresh_token_another_process_rotated() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let directory_handler = directory.to_path_buf();
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("GET", "/svms/aaaaaaaaaa") => {
                if req.header("authorization") != Some("Bearer access-1") {
                    problems.push(format!(
                        "record authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"id": "aaaaaaaaaa", "name": "web", "url": "https://aaaaaaaaaa.slashinfra.dev/bin/bash"}),
                )
            }
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("grant_type").map(String::as_str)
                    != Some("urn:ietf:params:oauth:grant-type:token-exchange")
                    || form.get("subject_token").map(String::as_str) != Some("access-1")
                {
                    problems.push(format!("exchange form: {form:?}"));
                }
                let mut saved = parse_json(
                    &std::fs::read(credentials_path(&directory_handler)).unwrap_or_default(),
                );
                saved["refresh_token"] = json!("refresh-2");
                write_credentials(&directory_handler, &saved);
                Reply::json(
                    200,
                    json!({
                        "access_token": "svm-1",
                        "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                        "token_type": "Bearer",
                        "expires_in": 900,
                    }),
                )
            }
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer svm-1") {
                    problems.push(format!(
                        "svm authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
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
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    let output = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let saved = parse_json(&std::fs::read(credentials_path(directory))?);
    assert_eq!(saved["refresh_token"], "refresh-2");
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    let key = login_key(&server.base, TEST_LOGIN_ID);
    assert_eq!(
        cache["entries"][&key]["machines_token"]["access_token"],
        "svm-1"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn expired_refresh_and_invalid_token_all_exit_three() -> Result<()> {
    // invalid_grant on refresh
    for failure_header in [
        None,
        Some(
            "Bearer error=\"invalid_token\", resource_metadata=\"https://api.test/.well-known/oauth-protected-resource\"",
        ),
    ] {
        let home = tempfile::tempdir()?;
        let directory = home.path();
        let refresh_ok = failure_header.is_some();
        let header_handler = failure_header.map(str::to_owned);
        let server = FakeServer::start(move |req, _base, problems| {
            check_bearer(req, problems);
            match (
                req.method.as_str(),
                req.path.split('?').next().unwrap_or(req.path.as_str()),
            ) {
                ("POST", "/oauth2/token") => {
                    if refresh_ok {
                        Reply::json(
                            200,
                            json!({"access_token": "access-2", "token_type": "Bearer", "expires_in": 900, "refresh_token": "refresh-2"}),
                        )
                    } else {
                        Reply::json(
                            400,
                            json!({"error": "invalid_grant", "error_description": "the login expired"}),
                        )
                    }
                }
                ("GET", "/whoami") => Reply::empty(401)
                    .with_header("WWW-Authenticate", header_handler.as_deref().unwrap_or("")),
                _ => Reply::empty(404),
            }
        });
        credentials_with_login(
            directory,
            &server.base,
            "access-old",
            now_seconds() + 10,
            "refresh-old",
        );
        let output = run_si(directory, &server.base, &["whoami"], &[])?;
        assert_eq!(
            output.status.code(),
            Some(3),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        let stderr = String::from_utf8(output.stderr)?;
        assert_eq!(
            stderr,
            "error: not logged in: the login expired; run si login (cli_error)\n  fix: retry; if it repeats, run si feedback \"not logged in: the login expired; run si login\"\n  docs: https://slashinfra.com/docs/reference/errors#cli_error\n"
        );
        server.assert_clean();
    }
    Ok(())
}

#[test]
fn whoami_login_prints_identity_and_accepts_a_legacy_login_expiry() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("GET", "/whoami") => Reply::json(
                200,
                json!({"org": "org-1", "org_name": "acme", "email": "ana@example.com", "role": "owner"}),
            ),
            _ => Reply::empty(404),
        }
    });
    let mut credentials = credentials_with_login(
        directory,
        &server.base,
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    credentials["login_expires_at"] = json!(rfc3339(now_seconds() - 1));
    write_credentials(directory, &credentials);
    let text = run_si(directory, &server.base, &["whoami"], &[])?;
    assert_eq!(
        text.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&text.stderr)
    );
    assert_eq!(
        String::from_utf8(text.stdout)?,
        "ana@example.com (org acme, role owner)\n"
    );
    let json_out = run_si(directory, &server.base, &["whoami", "--json"], &[])?;
    assert_eq!(json_out.status.code(), Some(0));
    assert_eq!(
        parse_json(&json_out.stdout),
        json!({
            "org": "org-1",
            "org_name": "acme",
            "email": "ana@example.com",
            "role": "owner",
        })
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn per_svm_exchange_is_cached_until_sixty_seconds_before_expiry() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let exchanges = Arc::new(AtomicUsize::new(0));
    let exchanges_handler = Arc::clone(&exchanges);
    let svm_calls = Arc::new(AtomicUsize::new(0));
    let svm_calls_handler = Arc::clone(&svm_calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("GET", "/svms/aaaaaaaaaa") => {
                if req.header("authorization") != Some("Bearer access-1") {
                    problems.push(format!(
                        "record authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"id": "aaaaaaaaaa", "name": "web", "url": "https://aaaaaaaaaa.slashinfra.dev/bin/bash"}),
                )
            }
            ("POST", "/oauth2/token") => {
                exchanges_handler.fetch_add(1, Ordering::SeqCst);
                let form = req.form();
                if form.get("grant_type").map(String::as_str)
                    != Some("urn:ietf:params:oauth:grant-type:token-exchange")
                    || form.get("client_id").map(String::as_str) != Some("si")
                    || form.get("subject_token").map(String::as_str) != Some("access-1")
                    || form.get("subject_token_type").map(String::as_str)
                        != Some("urn:ietf:params:oauth:token-type:access_token")
                    || form.get("resource").map(String::as_str) != Some(MACHINES)
                {
                    problems.push(format!("exchange form: {form:?}"));
                }
                Reply::json(
                    200,
                    json!({
                        "access_token": "svm-1",
                        "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                        "token_type": "Bearer",
                        "expires_in": 900,
                    }),
                )
            }
            ("POST", "/usr/bin/env") => {
                svm_calls_handler.fetch_add(1, Ordering::SeqCst);
                if req.header("authorization") != Some("Bearer svm-1") {
                    problems.push(format!(
                        "svm authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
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
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    for _ in 0..2 {
        let output = run_si(
            directory,
            &server.base,
            &["exec", "aaaaaaaaaa", "--", "true"],
            &[("SI_TEST_SVM_ORIGIN", &server.base)],
        )?;
        assert_eq!(
            output.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
    assert_eq!(exchanges.load(Ordering::SeqCst), 1);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 2);
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    let key = login_key(&server.base, TEST_LOGIN_ID);
    assert_eq!(
        cache["entries"][&key]["machines_token"]["access_token"],
        "svm-1"
    );
    assert!(
        cache["entries"][&key]["machines_token"]["expires_at"]
            .as_str()
            .is_some()
    );
    // A cached SVM token within 60 s of expiry is exchanged again.
    let mut near = cache.clone();
    near["entries"][&key]["machines_token"]["expires_at"] = json!(rfc3339(now_seconds() + 30));
    write_cache(directory, &near);
    let output = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(exchanges.load(Ordering::SeqCst), 2);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 3);
    server.assert_clean();
    Ok(())
}
