#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{FakeServer, Reply, Result, discovery, write_cache};
use process::run_si;
use serde_json::json;
use sha2::{Digest, Sha256};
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
        json!({"host_template": "{id}.slashinfra.dev", "svm_tokens": {}, "names": {}}),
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
fn an_exchange_names_one_host_and_carries_the_life_of_a_grant() -> Result<()> {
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
        json!({"host_template": "3000-{id}.slashinfra.dev", "svm_tokens": {}, "names": {}}),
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

    for (ttl, code, sent) in [
        (Some("5m"), 0, Some("300")),
        (None, 0, None),
        (Some("16m"), 2, None),
    ] {
        let before = server.requests().len();
        let mut args = vec![
            "svm",
            "grant",
            "create",
            "aaaaaaaaaa",
            "--method",
            "GET",
            "--path",
            "/home/user/**",
        ];
        args.extend(ttl.iter().flat_map(|ttl| ["--ttl", ttl]));
        let output = run_si(
            directory,
            &server.base,
            &args,
            &[("SI_API_KEY", KEY), ("SI_TEST_SVM_ORIGIN", &server.base)],
        )?;
        assert_eq!(
            output.status.code(),
            Some(code),
            "ttl {ttl:?}: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        let grants: Vec<_> = server.requests()[before..]
            .iter()
            .map(common::Request::form)
            .filter(|form| form.contains_key("authorization_details"))
            .collect();
        assert_eq!(grants.len(), usize::from(code == 0), "ttl {ttl:?}");
        if let Some(form) = grants.first() {
            assert_eq!(form.get("ttl_s").map(String::as_str), sent, "ttl {ttl:?}");
        }
    }
    server.assert_clean();
    Ok(())
}
