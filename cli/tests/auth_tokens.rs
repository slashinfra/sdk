#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, cache_path, check_bearer, credentials_path, credentials_with_login,
    discovery, now_seconds, parse_json,
};
use process::run_si;

use serde_json::json;
use std::os::unix::fs::PermissionsExt;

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
            "error: The login expired. (unauthorized)\n  fix: run si login, or set SI_API_KEY\n  next: si login\n  docs: https://slashinfra.com/docs/reference/errors.md#unauthorized\n"
        );
        server.assert_clean();
    }
    Ok(())
}
