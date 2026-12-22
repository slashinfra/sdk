#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, TEST_LOGIN_ID, cache_path, credentials_with_login, discovery,
    now_seconds, parse_json, write_credentials,
};
use process::run_si;
use serde_json::{Value, json};

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";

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
