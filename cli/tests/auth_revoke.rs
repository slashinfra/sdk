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
use std::sync::{Arc, atomic::Ordering};

#[test]
fn logout_revokes_deletes_and_reports_a_failed_revoke() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials = credentials_path(directory);
    let revoke_status = Arc::new(std::sync::atomic::AtomicU16::new(200));
    let status_handler = Arc::clone(&revoke_status);
    let server = FakeServer::start(move |req, _base, problems| {
        check_bearer(req, problems);
        if (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) == ("POST", "/oauth2/revoke")
        {
            let form = req.form();
            if form.get("token").map(String::as_str) != Some("refresh-1")
                || form.get("client_id").map(String::as_str) != Some("si")
                || form.get("token_type_hint").map(String::as_str) != Some("refresh_token")
            {
                problems.push(format!("revoke form: {form:?}"));
            }
            Reply::empty(status_handler.load(Ordering::SeqCst))
        } else {
            problems.push(format!("unexpected {} {}", req.method, req.path));
            Reply::empty(404)
        }
    });
    credentials_with_login(
        directory,
        &server.base,
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    let output = run_si(directory, &server.base, &["logout"], &[])?;
    assert_eq!(output.status.code(), Some(0));
    assert_eq!(String::from_utf8(output.stderr)?, "logged out\n");
    assert!(!credentials.exists());
    assert_eq!(server.requests().len(), 1);

    // Not logged in is a successful no-op.
    let again = run_si(directory, &server.base, &["logout"], &[])?;
    assert_eq!(again.status.code(), Some(0));
    assert_eq!(String::from_utf8(again.stderr)?, "not logged in\n");
    assert_eq!(server.requests().len(), 1);

    // A failed revoke still deletes the file and exits 1 with the message.
    credentials_with_login(
        directory,
        &server.base,
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    revoke_status.store(500, Ordering::SeqCst);
    let failed = run_si(directory, &server.base, &["logout"], &[])?;
    assert_eq!(failed.status.code(), Some(1));
    let stderr = String::from_utf8(failed.stderr)?;
    assert!(
        stderr.starts_with("error: logged out here; the server did not confirm the revoke ("),
        "{stderr}"
    );
    assert!(!credentials.exists());

    // --json success shape.
    credentials_with_login(
        directory,
        &server.base,
        "access-1",
        now_seconds() + 600,
        "refresh-1",
    );
    revoke_status.store(200, Ordering::SeqCst);
    let json_out = run_si(directory, &server.base, &["logout", "--json"], &[])?;
    assert_eq!(json_out.status.code(), Some(0));
    assert_eq!(parse_json(&json_out.stdout), json!({"logged_out": true}));
    server.assert_clean();
    Ok(())
}

#[test]
fn a_new_login_revokes_the_previous_refresh_token_after_the_new_one_is_saved() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials = credentials_path(directory);
    let saved_handler = credentials.clone();
    let cache_handler = cache_path(directory);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(""),
        ) {
            ("POST", "/device/code") => Reply::json(
                200,
                json!({
                    "device_code": "device-new",
                    "user_code": "NEW0-CODE",
                    "verification_uri_complete": "https://console.slashinfra.com/device?user_code=NEW0-CODE",
                    "expires_in": 1800,
                    "interval": 1,
                }),
            ),
            ("POST", "/oauth2/token") => Reply::json(
                200,
                json!({
                    "access_token": "access-new",
                    "token_type": "Bearer",
                    "expires_in": 900,
                    "refresh_token": "refresh-new",
                }),
            ),
            ("GET", "/whoami") => Reply::json(
                200,
                json!({"org": "org-2", "org_name": "other", "email": "bob@example.com", "role": "member"}),
            ),
            ("POST", "/oauth2/revoke") => {
                let form = req.form();
                if form.get("token").map(String::as_str) != Some("refresh-old") {
                    problems.push(format!("old refresh revoke form: {form:?}"));
                }
                let saved = parse_json(&std::fs::read(&saved_handler).unwrap_or_default());
                let cache = parse_json(&std::fs::read(&cache_handler).unwrap_or_default());
                let login_id = saved["login_id"].as_str().unwrap_or("");
                if saved["refresh_token"] != "refresh-new"
                    || cache["entries"][format!("{base}|login:{login_id}")]["api_token"]["access_token"]
                        != "access-new"
                {
                    problems.push(format!(
                        "old refresh token revoked before the new login was saved: {saved} {cache}"
                    ));
                }
                Reply::empty(200)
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
    let pending = run_si(directory, &server.base, &["--json", "login"], &[])?;
    assert_eq!(pending.status.code(), Some(75));
    let saved_pending = parse_json(&std::fs::read(&credentials)?);
    assert_eq!(saved_pending["refresh_token"], "refresh-old");
    assert_eq!(saved_pending["pending"]["device_code"], "device-new");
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
    assert_eq!(
        parse_json(&done.stdout),
        json!({"status": "logged_in", "email": "bob@example.com", "org": "other", "role": "member"})
    );
    let saved = parse_json(&std::fs::read(&credentials)?);
    let login_id = saved["login_id"].as_str().ok_or("login_id")?;
    let cache = parse_json(&std::fs::read(cache_path(directory))?);
    assert_eq!(
        cache["entries"][format!("{}|login:{login_id}", server.base)]["api_token"]["access_token"],
        "access-new"
    );
    assert_eq!(saved["refresh_token"], "refresh-new");
    assert_eq!(saved["email"], "bob@example.com");
    assert_eq!(
        server
            .requests()
            .iter()
            .filter(|request| request.path == "/oauth2/revoke")
            .count(),
        1
    );
    server.assert_clean();
    Ok(())
}
