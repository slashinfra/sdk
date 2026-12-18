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
use std::os::unix::fs::MetadataExt;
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

fn write_cache_entry(directory: &std::path::Path, base: &str, entry: Value) {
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
fn cached_disk_token_and_template_resolution_emit_cached_and_local_timing() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
    let server = FakeServer::start(|req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            problems.push(format!("discovery must not run: {}", req.path));
            return reply;
        }
        if (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) == ("POST", "/usr/bin/env")
        {
            if req.header("authorization") != Some("Bearer cached-machines-token") {
                problems.push(format!(
                    "machine authorization: {:?}",
                    req.header("authorization")
                ));
            }
            Reply::empty(200).with_header("x-exit-code", "0")
        } else {
            problems.push(format!("unexpected {} {}", req.method, req.path));
            Reply::empty(404)
        }
    });
    write_config(directory, &json!({ "api_url": server.base }))?;
    write_cache_entry(
        directory,
        &server.base,
        json!({
            "machines_token": {
                "access_token": "cached-machines-token",
                "expires_at": rfc3339(now_seconds() + 600),
            },
            "host_template": "{id}.slashinfra.dev",
        }),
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
    let events: Vec<Value> = String::from_utf8(output.stderr)?
        .lines()
        .map(serde_json::from_str)
        .collect::<std::result::Result<_, _>>()?;
    assert!(
        events
            .iter()
            .any(|event| event["si_timing"] == "resolve" && event["source"] == "local")
    );
    assert!(
        events
            .iter()
            .any(|event| event["si_timing"] == "token" && event["grant"] == "cached")
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn first_exec_without_a_template_looks_up_once_and_saves_the_template() -> Result<()> {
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
            ("GET", "/svms/aaaaaaaaaa") => Reply::json(
                200,
                json!({"id": "aaaaaaaaaa", "name": "web", "url": "ftp://aaaaaaaaaa.slashinfra.dev/bin/bash"}),
            ),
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
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert!(!output.status.success());
    let servers: Vec<_> = server
        .requests()
        .into_iter()
        .filter(|request| request.path.starts_with("/svms"))
        .map(|request| (request.method, request.path))
        .collect();
    assert_eq!(servers, vec![("GET".into(), "/svms/aaaaaaaaaa".into())]);
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}.slashinfra.dev");
    let second = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        second.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&second.stderr)
    );
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.path.starts_with("/svms"))
            .count(),
        1,
        "the saved template must serve the second exec without a control lookup"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn cached_name_re_resolves_after_svm_not_found_and_retries_with_the_new_id() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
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
            ("POST", "/oauth2/token") => token_reply(req, problems),
            ("GET", "/svms/web") => Reply::json(
                200,
                json!({"id": "bbbbbbbbbb", "name": "web", "url": "https://bbbbbbbbbb.slashinfra.dev/bin/bash"}),
            ),
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer machines-token") {
                    problems.push(format!(
                        "machine authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                if calls_handler.fetch_add(1, Ordering::SeqCst) == 0 {
                    Reply::empty(404).with_header("x-si-error", "svm_not_found")
                } else {
                    Reply::empty(200).with_header("x-exit-code", "0")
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
        &["svm", "exec", "web", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let paths: Vec<_> = server
        .requests()
        .into_iter()
        .map(|request| (request.method, request.path))
        .collect();
    assert_eq!(
        paths.iter().filter(|(_, path)| path == "/svms/web").count(),
        1,
        "{paths:?}"
    );
    assert_eq!(
        paths
            .iter()
            .filter(|(_, path)| path.starts_with("/svms"))
            .count(),
        1,
        "{paths:?}"
    );
    assert_eq!(
        paths
            .iter()
            .filter(|(method, path)| {
                method == "POST" && path.split('?').next() == Some("/usr/bin/env")
            })
            .count(),
        2
    );
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["names"]["|web"]["id"], "bbbbbbbbbb");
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
fn ls_saves_the_host_template_and_does_not_rewrite_an_unchanged_config() -> Result<()> {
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
            ("GET", "/svms") => Reply::json(
                200,
                json!({
                    "svms": [{
                        "id": "aaaaaaaaaa",
                        "name": "web",
                        "url": "https://aaaaaaaaaa-dev.slashinfra.dev/bin/bash",
                    }],
                    "next_cursor": null,
                }),
            ),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let output = run_si(
        directory,
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}-dev.slashinfra.dev");
    let inode = std::fs::metadata(cache_path(directory))?.ino();
    let second = run_si(
        directory,
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(second.status.code(), Some(0));
    assert_eq!(
        std::fs::metadata(cache_path(directory))?.ino(),
        inode,
        "an unchanged template must not rewrite cache.json"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn records_whose_host_does_not_start_with_the_id_skip_the_template() -> Result<()> {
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
            ("GET", "/svms") => Reply::json(
                200,
                json!({
                    "svms": [{
                        "id": "aaaaaaaaaa",
                        "name": "web",
                        "url": "https://preview.slashinfra.dev/bin/bash",
                    }],
                    "next_cursor": null,
                }),
            ),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let output = run_si(
        directory,
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(output.status.code(), Some(0));
    let cache =
        std::fs::read(cache_path(directory)).map_or(Value::Null, |bytes| parse_json(&bytes));
    assert!(
        cache["entries"][entry_key(&server.base)]
            .get("host_template")
            .is_none(),
        "{cache}"
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn create_and_fork_answers_save_the_template() -> Result<()> {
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
            ("POST", "/svms") => {
                let body = parse_json(&req.body);
                let (id, url) = if body.get("fork_of").is_some() {
                    ("bbbbbbbbbb", "https://bbbbbbbbbb.slashinfra.dev/bin/bash")
                } else {
                    ("aaaaaaaaaa", "https://aaaaaaaaaa.slashinfra.dev/bin/bash")
                };
                Reply::json(201, json!({"id": id, "url": url}))
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    for args in [
        vec!["svm", "create"],
        vec!["svm", "create", "--fork", "web"],
    ] {
        let output = run_si(directory, &server.base, &args, &[("SI_API_KEY", KEY)])?;
        assert_eq!(
            output.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}.slashinfra.dev");
    server.assert_clean();
    Ok(())
}

#[test]
fn typed_full_host_and_label_with_a_template_make_no_control_lookup() -> Result<()> {
    for reference in ["quiet-otter-k4m2.slashinfra.dev", "quiet-otter-k4m2"] {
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
            &["svm", "exec", reference, "--", "true"],
            &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
        )?;
        assert_eq!(
            output.status.code(),
            Some(0),
            "{reference}: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        let requests = server.requests();
        assert!(
            requests
                .iter()
                .all(|request| !request.path.starts_with("/svms")),
            "{reference}: {:?}",
            requests
                .iter()
                .map(|request| &request.path)
                .collect::<Vec<_>>()
        );
        server.assert_clean();
    }
    Ok(())
}

#[test]
fn label_without_a_template_resolves_through_the_api_and_caches_the_host() -> Result<()> {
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
            ("GET", "/svms/quiet-otter-k4m2") => Reply::json(
                200,
                json!({
                    "id": "k4m2p9q4ra",
                    "name": "build",
                    "host": "quiet-otter-k4m2-dev.slashinfra.dev",
                    "url": "https://quiet-otter-k4m2-dev.slashinfra.dev/bin/bash",
                }),
            ),
            ("POST", "/usr/bin/env") => Reply::empty(200).with_header("x-exit-code", "0"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    write_config(directory, &json!({ "api_url": server.base }))?;
    let envs = [
        ("SI_API_KEY", KEY),
        ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
    ];
    let first = run_si(
        directory,
        &server.base,
        &["svm", "exec", "quiet-otter-k4m2", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}-dev.slashinfra.dev");
    assert_eq!(cache["names"]["|quiet-otter-k4m2"]["id"], "k4m2p9q4ra");
    assert_eq!(
        cache["names"]["|quiet-otter-k4m2"]["host"],
        "quiet-otter-k4m2-dev.slashinfra.dev"
    );
    let second = run_si(
        directory,
        &server.base,
        &["svm", "exec", "quiet-otter-k4m2", "--", "true"],
        &envs,
    )?;
    assert_eq!(second.status.code(), Some(0));
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.path.starts_with("/svms"))
            .count(),
        1
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_name_cache_entry_saves_the_record_host_and_an_old_entry_still_works() -> Result<()> {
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
            ("GET", "/svms/web") => Reply::json(
                200,
                json!({
                    "id": "k4m2p9q4ra",
                    "name": "web",
                    "host": "quiet-otter-k4m2.slashinfra.dev",
                    "url": "https://quiet-otter-k4m2.slashinfra.dev/bin/bash",
                }),
            ),
            ("POST", "/usr/bin/env") => Reply::empty(200).with_header("x-exit-code", "0"),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    write_config(directory, &json!({ "api_url": server.base }))?;
    let envs = [
        ("SI_API_KEY", KEY),
        ("SI_TEST_SVM_ORIGIN", server.base.as_str()),
    ];
    let first = run_si(
        directory,
        &server.base,
        &["svm", "exec", "web", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}.slashinfra.dev");
    assert_eq!(
        cache["names"]["|web"]["host"],
        "quiet-otter-k4m2.slashinfra.dev"
    );
    let second = run_si(
        directory,
        &server.base,
        &["svm", "exec", "web", "--", "true"],
        &envs,
    )?;
    assert_eq!(second.status.code(), Some(0));
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.path == "/svms/web")
            .count(),
        1
    );

    let old = tempfile::tempdir()?;
    let old_directory = old.path();
    ready_config(old_directory)?;
    write_config(old_directory, &json!({ "api_url": server.base }))?;
    write_cache_entry(
        old_directory,
        &server.base,
        json!({
            "host_template": "{id}-dev.slashinfra.dev",
            "names": {"|web": {"id": "aaaaaaaaaa", "saved_at": rfc3339(now_seconds())}},
        }),
    );
    let before = server
        .requests()
        .iter()
        .filter(|request| request.path.starts_with("/svms"))
        .count();
    let old_run = run_si(
        old_directory,
        &server.base,
        &["svm", "exec", "web", "--", "true"],
        &envs,
    )?;
    assert_eq!(
        old_run.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&old_run.stderr)
    );
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.path.starts_with("/svms"))
            .count(),
        before
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn a_record_host_takes_precedence_over_its_url_for_the_template() -> Result<()> {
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
            ("GET", "/svms") => Reply::json(
                200,
                json!({
                    "svms": [{
                        "id": "k4m2p9q4ra",
                        "name": "web",
                        "host": "quiet-otter-k4m2-dev.slashinfra.dev",
                        "url": "https://aaaaaaaaaa.slashinfra.dev/bin/bash",
                    }],
                    "next_cursor": null,
                }),
            ),
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let output = run_si(
        directory,
        &server.base,
        &["svm", "ls"],
        &[("SI_API_KEY", KEY)],
    )?;
    assert_eq!(output.status.code(), Some(0));
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["host_template"], "{id}-dev.slashinfra.dev");
    server.assert_clean();
    Ok(())
}

#[test]
fn svm_not_found_on_a_label_resolves_through_the_api_once_and_retries() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    ready_config(directory)?;
    let machine_calls = Arc::new(AtomicUsize::new(0));
    let machine_handler = Arc::clone(&machine_calls);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/oauth2/token") => token_reply(req, problems),
            ("GET", "/svms/quiet-otter-k4m2") => Reply::json(
                200,
                json!({
                    "id": "k4m2p9q4ra",
                    "name": "build",
                    "host": "quiet-otter-k4m2.slashinfra.dev",
                    "url": "https://quiet-otter-k4m2.slashinfra.dev/bin/bash",
                }),
            ),
            ("POST", "/usr/bin/env") => {
                if machine_handler.fetch_add(1, Ordering::SeqCst) == 0 {
                    Reply::empty(404).with_header("x-si-error", "svm_not_found")
                } else {
                    Reply::empty(200).with_header("x-exit-code", "0")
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
            "names": {"|quiet-otter-k4m2": {"id": "aaaaaaaaaa", "saved_at": rfc3339(now_seconds())}},
        }),
    );
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "quiet-otter-k4m2", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let requests = server.requests();
    assert_eq!(
        requests
            .iter()
            .filter(|request| request.path == "/svms/quiet-otter-k4m2")
            .count(),
        1
    );
    assert_eq!(machine_calls.load(Ordering::SeqCst), 2);
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["names"]["|quiet-otter-k4m2"]["id"], "k4m2p9q4ra");
    server.assert_clean();
    Ok(())
}

#[test]
fn svm_not_found_on_a_full_host_does_not_look_it_up_again() -> Result<()> {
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
                Reply::empty(404).with_header("x-si-error", "svm_not_found")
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
        &[
            "svm",
            "exec",
            "quiet-otter-k4m2.slashinfra.dev",
            "--",
            "true",
        ],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(output.status.code(), Some(4));
    assert!(
        server
            .requests()
            .iter()
            .all(|request| !request.path.starts_with("/svms"))
    );
    server.assert_clean();
    Ok(())
}

#[test]
fn typed_hosts_outside_the_saved_template_get_no_token_and_fail_with_svm_not_found() -> Result<()> {
    for reference in [
        "k4m2p9q4ra.evil.example",
        "quiet-otter-k4m2.evil.example",
        "a.b",
    ] {
        let home = tempfile::tempdir()?;
        let directory = home.path();
        ready_config(directory)?;
        let host_server = FakeServer::start(|_req, _base, problems| {
            problems.push("the server of a typed host must receive no request".into());
            Reply::empty(500)
        });
        let api_server = FakeServer::start(|req, base, problems| {
            if let Some(reply) = discovery(req, base) {
                return reply;
            }
            match (
                req.method.as_str(),
                req.path.split('?').next().unwrap_or(req.path.as_str()),
            ) {
                ("POST", "/oauth2/token") => token_reply(req, problems),
                (
                    "GET",
                    "/svms/k4m2p9q4ra.evil.example"
                    | "/svms/quiet-otter-k4m2.evil.example"
                    | "/svms/a.b",
                ) => Reply::json(
                    404,
                    json!({"error": "This SVM does not exist.", "code": "svm_not_found"}),
                ),
                _ => {
                    problems.push(format!("unexpected {} {}", req.method, req.path));
                    Reply::empty(404)
                }
            }
        });
        write_config(directory, &json!({ "api_url": api_server.base }))?;
        write_cache_entry(
            directory,
            &api_server.base,
            json!({
                "host_template": "{id}.slashinfra.dev",
                "machines_token": {
                    "access_token": "cached-machines-token",
                    "expires_at": rfc3339(now_seconds() + 600),
                },
            }),
        );
        let output = run_si(
            directory,
            &api_server.base,
            &["--json", "svm", "exec", reference, "--", "true"],
            &[
                ("SI_API_KEY", KEY),
                ("SI_TEST_SVM_ORIGIN", host_server.base.as_str()),
            ],
        )?;
        assert_eq!(
            output.status.code(),
            Some(4),
            "{reference}: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        let error = parse_json(&output.stderr);
        assert_eq!(error["code"], "svm_not_found", "{reference}: {error}");
        assert_eq!(error["error"], "This SVM does not exist.", "{reference}");
        let host_requests: Vec<_> = host_server
            .requests()
            .into_iter()
            .map(|request| (request.method, request.path))
            .collect();
        assert!(
            host_requests.is_empty(),
            "{reference}: the server of the typed host received {host_requests:?}"
        );
        assert!(
            api_server
                .requests()
                .iter()
                .any(|request| request.method == "GET"
                    && request.path == format!("/svms/{reference}")),
            "{reference}: the API did not resolve the reference"
        );
        host_server.assert_clean();
        api_server.assert_clean();
    }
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

#[test]
fn a_legacy_machines_token_is_used_only_for_the_saved_template_resource() -> Result<()> {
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
            ("POST", "/oauth2/token") => {
                let form = req.form();
                match form.get("resource").map(String::as_str) {
                    Some(resource) if resource == base => Reply::json(
                        200,
                        json!({"access_token": "key-token", "token_type": "Bearer", "expires_in": 900}),
                    ),
                    Some("https://other.example") => Reply::json(
                        200,
                        json!({"access_token": "other-token", "token_type": "Bearer", "expires_in": 900}),
                    ),
                    _ => {
                        problems.push(format!("unexpected token request: {form:?}"));
                        Reply::empty(400)
                    }
                }
            }
            ("GET", "/svms/aaaaaaaaaa.other.example") => {
                if req.header("authorization") != Some("Bearer key-token") {
                    problems.push(format!(
                        "record authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"id": "aaaaaaaaaa", "name": "web", "url": "https://preview.other.example/bin/bash"}),
                )
            }
            ("POST", "/usr/bin/env") => {
                if req.header("authorization") != Some("Bearer other-token") {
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
                "access_token": "legacy-token",
                "expires_at": rfc3339(now_seconds() + 600),
            },
        }),
    );
    let output = run_si(
        directory,
        &server.base,
        &["svm", "exec", "aaaaaaaaaa.other.example", "--", "true"],
        &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
    )?;
    assert_eq!(
        output.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let cache = read_cache_entry(directory, &server.base)?;
    assert_eq!(cache["machines_token"]["access_token"], "other-token");
    assert_eq!(cache["machines_token"]["resource"], "https://other.example");
    server.assert_clean();
    Ok(())
}
