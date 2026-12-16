#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use base64ct::{Base64, Encoding};
use common::{
    FakeServer, Reply, Result, cache_path, credentials_path, discovery, now_seconds, parse_json,
    rfc3339,
};
use process::run_si;

use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::os::unix::fs::PermissionsExt;
use std::sync::{
    Arc,
    atomic::{AtomicBool, AtomicUsize, Ordering},
};

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";
const RESOURCE: &str = "https://aaaaaaaaaa.slashinfra.dev";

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

fn entry_key(base: &str, hash: &str) -> String {
    format!("{base}|key:{hash}")
}

fn key_cache(directory: &std::path::Path, base: &str, hash: &str) -> Result<Value> {
    let path = cache_path(directory);
    assert_eq!(
        std::fs::metadata(&path)?.permissions().mode() & 0o777,
        0o600
    );
    let text = std::fs::read_to_string(&path)?;
    assert!(!text.contains("secret-value"), "{text}");
    assert!(!text.contains(KEY), "{text}");
    let cache = parse_json(text.as_bytes());
    assert!(
        cache["entries"].get(entry_key(base, hash)).is_some(),
        "{cache}"
    );
    Ok(cache)
}

fn write_key_cache(directory: &std::path::Path, cache: &Value) -> Result<()> {
    let path = cache_path(directory);
    std::fs::write(&path, serde_json::to_string_pretty(cache)?)?;
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600))?;
    Ok(())
}

#[test]
fn api_key_client_credentials_bearer_exchange_and_old_key() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    // An unreadable credentials file proves SI_API_KEY never reads it.
    std::fs::write(credentials_path(directory), "not json")?;
    let calls = Arc::new(AtomicUsize::new(0));
    let calls_handler = Arc::clone(&calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let expected = format!(
                    "Basic {}",
                    Base64::encode_string(b"key_abcdefghijklmnopqrst:secret-value")
                );
                if req.header("authorization") != Some(expected.as_str()) {
                    problems.push(format!("basic auth: {:?}", req.header("authorization")));
                }
                let form = req.form();
                if form.get("grant_type").map(String::as_str) == Some("client_credentials") {
                    calls_handler.fetch_add(1, Ordering::SeqCst);
                    if form.get("resource").map(String::as_str) != Some(base) {
                        problems.push(format!("client credentials resource: {form:?}"));
                    }
                    Reply::json(
                        200,
                        json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900, "scope": "si:member"}),
                    )
                } else if form.get("grant_type").map(String::as_str)
                    == Some("urn:ietf:params:oauth:grant-type:token-exchange")
                {
                    if form.get("subject_token").map(String::as_str) != Some("key-token")
                        || form.get("resource").map(String::as_str)
                            != Some("https://aaaaaaaaaa.slashinfra.dev")
                    {
                        problems.push(format!("key exchange form: {form:?}"));
                    }
                    Reply::json(
                        200,
                        json!({"access_token": "key-svm-token", "token_type": "Bearer", "expires_in": 900}),
                    )
                } else {
                    problems.push(format!("unexpected token form: {form:?}"));
                    Reply::empty(400)
                }
            }
            ("GET", "/whoami") => {
                if req.header("authorization") != Some("Bearer key-token") {
                    problems.push(format!(
                        "whoami authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"org": "acme", "role": "member", "key": {"id": "key_abcdefghijklmnopqrst", "name": "laptop", "expires_at": null}}),
                )
            }
            ("GET", "/svms/aaaaaaaaaa") => Reply::json(
                200,
                json!({"id": "aaaaaaaaaa", "name": "web", "url": "https://aaaaaaaaaa.slashinfra.dev/bin/bash"}),
            ),
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer key-svm-token") {
                    problems.push(format!(
                        "svm key authorization: {:?}",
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
    let key = "si_key_abcdefghijklmnopqrst.secret-value";
    let text = run_si(directory, &server.base, &["whoami"], &[("SI_API_KEY", key)])?;
    assert_eq!(
        text.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&text.stderr)
    );
    assert_eq!(text.stdout, b"key laptop (org acme, role member)\n");
    let json_out = run_si(
        directory,
        &server.base,
        &["whoami", "--json"],
        &[("SI_API_KEY", key)],
    )?;
    assert_eq!(json_out.status.code(), Some(0));
    assert_eq!(
        parse_json(&json_out.stdout),
        json!({"org": "acme", "role": "member", "key": {"id": "key_abcdefghijklmnopqrst", "name": "laptop", "expires_at": null}})
    );
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    let exec = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_API_KEY", key), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        exec.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&exec.stderr)
    );
    // The credentials file was never read or rewritten.
    assert_eq!(
        std::fs::read_to_string(credentials_path(directory))?,
        "not json"
    );

    let old_server = FakeServer::start(move |_req, _base, problems| {
        problems.push("an old key must be refused before any request".into());
        Reply::empty(500)
    });
    let old = run_si(
        directory,
        &old_server.base,
        &["whoami"],
        &[("SI_API_KEY", "si_old_key_without_dot")],
    )?;
    assert_eq!(old.status.code(), Some(3));
    assert!(
        String::from_utf8(old.stderr)?
            .contains("SI_API_KEY holds an old key; create a new key in the console"),
        "old key message"
    );
    assert!(old_server.requests().is_empty());
    server.assert_clean();
    Ok(())
}

#[test]
fn workload_source_runs_the_identity_program_and_uses_jwt_bearer() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path().join("config");
    let identity = home.path().join("si-identity");
    let audience_log = home.path().join("audiences.txt");
    let script = format!(
        "#!/bin/sh\nprintf '%s\\n' \"$2\" >> \"{}\"\nprintf 'workload-assertion'\n",
        audience_log.display()
    );
    std::fs::write(&identity, script)?;
    std::fs::set_permissions(&identity, std::fs::Permissions::from_mode(0o755))?;
    let token_requests = Arc::new(AtomicUsize::new(0));
    let token_requests_handler = Arc::clone(&token_requests);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                token_requests_handler.fetch_add(1, Ordering::SeqCst);
                let form = req.form();
                if form.get("grant_type").map(String::as_str)
                    != Some("urn:ietf:params:oauth:grant-type:jwt-bearer")
                    || form.get("client_id").map(String::as_str) != Some("svm")
                    || form.get("assertion").map(String::as_str) != Some("workload-assertion")
                {
                    problems.push(format!("jwt bearer form: {form:?}"));
                }
                let resource = form.get("resource").map_or("", String::as_str);
                let token = if resource == "https://aaaaaaaaaa.slashinfra.dev" {
                    "workload-svm-token"
                } else {
                    "workload-token"
                };
                if resource != base && resource != "https://aaaaaaaaaa.slashinfra.dev" {
                    problems.push(format!("workload resource: {resource}"));
                }
                Reply::json(
                    200,
                    json!({"access_token": token, "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("GET", "/whoami") => {
                if req.header("authorization") != Some("Bearer workload-token") {
                    problems.push(format!(
                        "workload whoami auth: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"svm": {"id": "aaaaaaaaaa", "name": "build-1", "project": "proj_1", "labels": {}}}),
                )
            }
            ("GET", "/svms/aaaaaaaaaa") => Reply::json(
                200,
                json!({"id": "aaaaaaaaaa", "name": "build-1", "url": "https://aaaaaaaaaa.slashinfra.dev/bin/bash"}),
            ),
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer workload-svm-token") {
                    problems.push(format!(
                        "workload svm auth: {:?}",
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
    let identity_env = identity.to_string_lossy().into_owned();
    let envs = [("SI_TEST_SVM_IDENTITY_PATH", identity_env.as_str())];
    let output = run_si(&directory, &server.base, &["whoami", "--json"], &envs)?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(
        parse_json(&output.stdout),
        json!({"svm": {"id": "aaaaaaaaaa", "name": "build-1", "project": "proj_1", "labels": {}}})
    );
    let exec = run_si(
        &directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &[
            ("SI_TEST_SVM_IDENTITY_PATH", identity_env.as_str()),
            ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
        ],
    )?;
    assert_eq!(
        exec.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&exec.stderr)
    );
    assert_eq!(token_requests.load(Ordering::SeqCst), 2);
    assert_eq!(
        std::fs::read_to_string(&audience_log)?,
        format!(
            "{}/oauth2/token\n{}/oauth2/token\n",
            server.base, server.base
        )
    );
    assert!(!credentials_path(&directory).exists());
    server.assert_clean();
    Ok(())
}

#[test]
fn api_key_exec_caches_discovery_and_tokens_on_disk() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials_calls = Arc::new(AtomicUsize::new(0));
    let credentials_handler = Arc::clone(&credentials_calls);
    let exchanges = Arc::new(AtomicUsize::new(0));
    let exchanges_handler = Arc::clone(&exchanges);
    let svm_calls = Arc::new(AtomicUsize::new(0));
    let svm_calls_handler = Arc::clone(&svm_calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("grant_type").map(String::as_str) {
                    Some("client_credentials") => {
                        credentials_handler.fetch_add(1, Ordering::SeqCst);
                        Reply::json(
                            200,
                            json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
                        exchanges_handler.fetch_add(1, Ordering::SeqCst);
                        if form.get("subject_token").map(String::as_str) != Some("key-token")
                            || form.get("resource").map(String::as_str) != Some(RESOURCE)
                        {
                            problems.push(format!("exchange form: {form:?}"));
                        }
                        Reply::json(
                            200,
                            json!({"access_token": "key-svm-token", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    _ => {
                        problems.push(format!("unexpected token form: {form:?}"));
                        Reply::empty(400)
                    }
                }
            }
            ("POST", "/usr/bin/env") => {
                svm_calls_handler.fetch_add(1, Ordering::SeqCst);
                if req.header("authorization") != Some("Bearer key-svm-token") {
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
    let envs = [
        ("SI_API_KEY", KEY),
        ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
    ];
    for _ in 0..2 {
        let output = run_si(
            directory,
            &server.base,
            &["exec", "aaaaaaaaaa", "--", "true"],
            &envs,
        )?;
        assert_eq!(
            output.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 1);
    assert_eq!(exchanges.load(Ordering::SeqCst), 1);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 2);
    let hash = sha256_hex("key_abcdefghijklmnopqrst");
    let cache = key_cache(directory, &server.base, &hash)?;
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["api_token"]["access_token"],
        "key-token"
    );
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["svm_tokens"][RESOURCE]["access_token"],
        "key-svm-token"
    );
    assert!(
        cache["entries"][entry_key(&server.base, &hash)]["discovery"]["token_endpoint"].is_string()
    );

    let mut near_access = cache.clone();
    near_access["entries"][entry_key(&server.base, &hash)]["api_token"]["expires_at"] =
        json!(rfc3339(now_seconds() + 30));
    write_key_cache(directory, &near_access)?;
    let output = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 2);
    assert_eq!(exchanges.load(Ordering::SeqCst), 1);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 3);

    let saved = key_cache(directory, &server.base, &hash)?;
    let mut near_resource = saved.clone();
    near_resource["entries"][entry_key(&server.base, &hash)]["svm_tokens"][RESOURCE]["expires_at"] =
        json!(rfc3339(now_seconds() + 30));
    write_key_cache(directory, &near_resource)?;
    let output = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 2);
    assert_eq!(exchanges.load(Ordering::SeqCst), 2);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 4);
    server.assert_clean();
    Ok(())
}

#[test]
fn cached_api_key_access_token_rejected_with_401_is_refetched_once() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials_calls = Arc::new(AtomicUsize::new(0));
    let credentials_handler = Arc::clone(&credentials_calls);
    let listings = Arc::new(AtomicUsize::new(0));
    let listings_handler = Arc::clone(&listings);
    let reject_first = Arc::new(AtomicBool::new(false));
    let reject_handler = Arc::clone(&reject_first);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let attempt = credentials_handler.fetch_add(1, Ordering::SeqCst);
                let token = if attempt == 0 {
                    "key-token-old"
                } else {
                    "key-token-new"
                };
                Reply::json(
                    200,
                    json!({"access_token": token, "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("GET", "/svms") => {
                listings_handler.fetch_add(1, Ordering::SeqCst);
                let authorization = req.header("authorization");
                if authorization == Some("Bearer key-token-old") {
                    if reject_handler.load(Ordering::SeqCst) {
                        return Reply::empty(401)
                            .with_header("WWW-Authenticate", "Bearer error=\"invalid_token\"");
                    }
                } else if authorization != Some("Bearer key-token-new") {
                    problems.push(format!("svms authorization: {authorization:?}"));
                }
                Reply::json(200, json!({"svms": [], "next_cursor": null}))
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let first = run_si(
        directory,
        &server.base,
        &["--json", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    reject_first.store(true, Ordering::SeqCst);
    let second = run_si(
        directory,
        &server.base,
        &["--json", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(parse_json(&second.stdout), json!([]));
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 2);
    assert_eq!(listings.load(Ordering::SeqCst), 3);
    let hash = sha256_hex("key_abcdefghijklmnopqrst");
    let cache = key_cache(directory, &server.base, &hash)?;
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["api_token"]["access_token"],
        "key-token-new"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn cached_api_key_resource_token_rejected_with_401_is_refetched_once() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials_calls = Arc::new(AtomicUsize::new(0));
    let credentials_handler = Arc::clone(&credentials_calls);
    let exchanges = Arc::new(AtomicUsize::new(0));
    let exchanges_handler = Arc::clone(&exchanges);
    let svm_calls = Arc::new(AtomicUsize::new(0));
    let svm_calls_handler = Arc::clone(&svm_calls);
    let reject_old = Arc::new(AtomicBool::new(false));
    let reject_handler = Arc::clone(&reject_old);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("grant_type").map(String::as_str) {
                    Some("client_credentials") => {
                        credentials_handler.fetch_add(1, Ordering::SeqCst);
                        Reply::json(
                            200,
                            json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
                        let attempt = exchanges_handler.fetch_add(1, Ordering::SeqCst);
                        let token = if attempt == 0 {
                            "key-svm-old"
                        } else {
                            "key-svm-new"
                        };
                        Reply::json(
                            200,
                            json!({"access_token": token, "token_type": "Bearer", "expires_in": 900}),
                        )
                    }
                    _ => {
                        problems.push(format!("unexpected token form: {form:?}"));
                        Reply::empty(400)
                    }
                }
            }
            ("POST", "/usr/bin/env") => {
                svm_calls_handler.fetch_add(1, Ordering::SeqCst);
                let authorization = req.header("authorization");
                if authorization == Some("Bearer key-svm-old") {
                    if reject_handler.load(Ordering::SeqCst) {
                        return Reply::empty(401)
                            .with_header("WWW-Authenticate", "Bearer error=\"invalid_token\"");
                    }
                } else if authorization != Some("Bearer key-svm-new") {
                    problems.push(format!("svm authorization: {authorization:?}"));
                }
                Reply::empty(200).with_header("x-exit-code", "0")
            }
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
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    reject_old.store(true, Ordering::SeqCst);
    let second = run_si(
        directory,
        &server.base,
        &["exec", "aaaaaaaaaa", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 1);
    assert_eq!(exchanges.load(Ordering::SeqCst), 2);
    assert_eq!(svm_calls.load(Ordering::SeqCst), 3);
    let hash = sha256_hex("key_abcdefghijklmnopqrst");
    let cache = key_cache(directory, &server.base, &hash)?;
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["api_token"]["access_token"],
        "key-token"
    );
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["svm_tokens"][RESOURCE]["access_token"],
        "key-svm-new"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn key_token_cache_within_sixty_seconds_refreshes() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials_calls = Arc::new(AtomicUsize::new(0));
    let credentials_handler = Arc::clone(&credentials_calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => {
                credentials_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
                )
            }
            ("GET", "/svms") => Reply::json(200, json!({"svms": [], "next_cursor": null})),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let envs = [("SI_API_KEY", KEY)];
    let first = run_si(directory, &server.base, &["--json", "ls"], &envs)?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    let hash = sha256_hex("key_abcdefghijklmnopqrst");
    let cache = key_cache(directory, &server.base, &hash)?;
    assert_eq!(
        cache["entries"][entry_key(&server.base, &hash)]["api_token"]["access_token"],
        "key-token"
    );
    let mut near = cache.clone();
    near["entries"][entry_key(&server.base, &hash)]["api_token"]["expires_at"] =
        json!(rfc3339(now_seconds() + 30));
    write_key_cache(directory, &near)?;
    let second = run_si(directory, &server.base, &["--json", "ls"], &envs)?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(credentials_calls.load(Ordering::SeqCst), 2);
    let refreshed = key_cache(directory, &server.base, &hash)?;
    let expires_at =
        refreshed["entries"][entry_key(&server.base, &hash)]["api_token"]["expires_at"]
            .as_str()
            .ok_or("access expires_at is not a string")?;
    assert!(expires_at > rfc3339(now_seconds() + 60).as_str());
    server.assert_clean();
    Ok(())
}
