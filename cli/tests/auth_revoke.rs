#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, check_bearer, credentials_path, credentials_with_login, now_seconds,
    parse_json,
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
