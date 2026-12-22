#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, cache_path, discovery, now_seconds, parse_json, rfc3339, write_cache,
};
use process::run_si;

use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";

fn ready_config(directory: &std::path::Path) -> Result<()> {
    std::fs::write(
        directory.join("latest.json"),
        json!({ "checked_at": now_seconds(), "version": "0.0.0" }).to_string(),
    )?;
    Ok(())
}

fn write_config(directory: &std::path::Path, config: &Value) -> Result<()> {
    std::fs::write(
        directory.join("config.json"),
        serde_json::to_vec_pretty(config)?,
    )?;
    Ok(())
}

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

fn write_cache_entry(directory: &std::path::Path, base: &str, mut entry: Value) {
    if let Some(object) = entry.as_object_mut() {
        object.entry("svm_tokens").or_insert_with(|| json!({}));
        object.entry("names").or_insert_with(|| json!({}));
    }
    let mut entries = serde_json::Map::new();
    entries.insert(entry_key(base), entry);
    write_cache(directory, &json!({"entries": entries}));
}

fn read_cache_entry(directory: &std::path::Path, base: &str) -> Result<Value> {
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    Ok(cache["entries"][entry_key(base)].clone())
}

fn token_reply(req: &common::Request, problems: &mut Vec<String>) -> Reply {
    let form = req.form();
    match form.get("grant_type").map(String::as_str) {
        Some("client_credentials") => {
            let token =
                if form.get("resource").map(String::as_str) == Some("https://slashinfra.dev") {
                    "machines-token"
                } else {
                    "key-token"
                };
            Reply::json(
                200,
                json!({"access_token": token, "token_type": "Bearer", "expires_in": 900}),
            )
        }
        Some("urn:ietf:params:oauth:grant-type:token-exchange") => {
            let access_token = match form.get("resource").map(String::as_str) {
                Some("https://aaaaaaaaaa.slashinfra.dev") => "svm-old",
                Some("https://bbbbbbbbbb.slashinfra.dev") => "svm-new",
                Some(resource) => {
                    problems.push(format!("unexpected exchange resource: {resource}"));
                    "svm-other"
                }
                None => {
                    problems.push(format!("exchange without resource: {form:?}"));
                    "svm-other"
                }
            };
            Reply::json(
                200,
                json!({"access_token": access_token, "token_type": "Bearer", "expires_in": 900}),
            )
        }
        other => {
            problems.push(format!("unexpected token grant: {other:?}"));
            Reply::empty(400)
        }
    }
}

#[test]
fn exec_with_a_saved_template_makes_no_control_lookup_and_timing_is_local() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => token_reply(req, problems),
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!(
                        "machine authorization: {:?}",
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
    write_config(directory, &json!({ "api_url": server.base }))?;
    write_cache_entry(
        directory,
        &server.base,
        json!({"host_template": "{id}.slashinfra.dev"}),
    );
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &[
            ("SI_API_KEY", KEY),
            ("SI_TEST_SVM_ORIGIN", &server.base),
            ("SI_TIMING", "1"),
        ],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let requests = server.requests();
    assert!(
        requests.iter().any(|request| request.method == "POST"
            && request.path.split('?').next() == Some("/usr/bin/env")),
        "the exec request must reach the machine host"
    );
    assert!(
        requests
            .iter()
            .all(|request| !request.path.starts_with("/svms")),
        "a saved template must make no control lookup: {:?}",
        requests
            .iter()
            .map(|request| &request.path)
            .collect::<Vec<_>>()
    );
    let events: Vec<Value> = String::from_utf8(output.stderr)?
        .lines()
        .map(serde_json::from_str)
        .collect::<std::result::Result<_, _>>()?;
    let resolve = events
        .iter()
        .find(|event| event["si_timing"] == "resolve")
        .ok_or("no resolve timing event")?;
    assert_eq!(resolve["source"], "local");
    server.assert_clean();
    Ok(())
}

#[test]
fn retry_after_svm_not_found_resends_a_request_body() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
    let jobs_calls = Arc::new(AtomicUsize::new(0));
    let jobs_handler = Arc::clone(&jobs_calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => token_reply(req, problems),
            ("GET", "/svms/web") => Reply::json(
                200,
                json!({"id": "bbbbbbbbbb", "name": "web", "url": "https://bbbbbbbbbb.slashinfra.dev/bin/bash"}),
            ),
            ("POST", "/usr/bin/job") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!(
                        "machine authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                if req.body != b"echo hi" {
                    problems.push(format!("job body: {:?}", req.body));
                }
                if jobs_handler.fetch_add(1, Ordering::SeqCst) == 0 {
                    Reply::empty(404).with_header("x-si-error", "svm_not_found")
                } else {
                    Reply::json(200, json!(7)).with_header("x-exit-code", "0")
                }
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    write_config(directory, &json!({ "api_url": server.base }))?;
    write_cache_entry(
        directory,
        &server.base,
        json!({
            "host_template": "{id}.slashinfra.dev",
            "names": {"|web": {"id": "aaaaaaaaaa", "saved_at": rfc3339(now_seconds())}},
        }),
    );
    let output = run_si(
        directory,
        &server.base,
        &["svm", "job", "start", "web", "-c", "echo hi"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(output.stdout, b"7\n");
    let jobs: Vec<_> = server
        .requests()
        .into_iter()
        .filter(|request| request.path.split('?').next() == Some("/usr/bin/job"))
        .collect();
    assert_eq!(jobs.len(), 2);
    assert!(jobs.iter().all(|request| request.body == b"echo hi"));
    server.assert_clean();
    Ok(())
}

#[test]
fn cached_machines_token_is_used_only_for_its_resource() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
    let token_requests = Arc::new(AtomicUsize::new(0));
    let token_handler = Arc::clone(&token_requests);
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
                if form.get("grant_type").map(String::as_str) == Some("client_credentials")
                    && form.get("resource").map(String::as_str) == Some("https://slashinfra.dev")
                {
                    token_handler.fetch_add(1, Ordering::SeqCst);
                    Reply::json(
                        200,
                        json!({"access_token": "machines-token", "token_type": "Bearer", "expires_in": 900}),
                    )
                } else {
                    problems.push(format!("unexpected token request: {form:?}"));
                    Reply::empty(400)
                }
            }
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!(
                        "machine authorization: {:?}",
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
    write_config(directory, &json!({ "api_url": server.base }))?;
    write_cache_entry(
        directory,
        &server.base,
        json!({
            "host_template": "{id}.slashinfra.dev",
            "machines_token": {
                "access_token": "other-resource-token",
                "expires_at": rfc3339(now_seconds() + 600),
                "resource": "https://other.example",
            },
        }),
    );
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
    assert_eq!(token_requests.load(Ordering::SeqCst), 1);
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["machines_token"]["access_token"], "machines-token");
    assert_eq!(
        cache["machines_token"]["resource"],
        "https://slashinfra.dev"
    );
    server.assert_clean();
    Ok(())
}
