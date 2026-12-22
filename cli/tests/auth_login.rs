#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, cache_path, check_bearer, credentials_path, discovery, parse_json,
    si_command,
};
use process::run_in_pty;

use serde_json::{Value, json};
use std::os::unix::fs::PermissionsExt;
use std::sync::{
    Arc,
    atomic::{AtomicUsize, Ordering},
};
use std::thread;
use std::time::Duration;

#[test]
fn discovery_interactive_login_with_approval_and_private_credentials() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path().join("config with spaces");
    let credentials = credentials_path(&directory);
    let polls = Arc::new(AtomicUsize::new(0));
    let polls_handler = Arc::clone(&polls);
    let home_handler = home.path().to_path_buf();
    let browser = home.path().join("open");
    let marker = home.path().join("opened-url");
    let script = format!("#!/bin/sh\nprintf '%s' \"$1\" > \"{}\"\n", marker.display());
    std::fs::write(&browser, script)?;
    std::fs::set_permissions(&browser, std::fs::Permissions::from_mode(0o755))?;
    std::fs::copy(&browser, home.path().join("xdg-open"))?;
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/device/code") => {
                let form = req.form();
                if form.get("client_id").map(String::as_str) != Some("si")
                    || form.get("resource").map(String::as_str) != Some(base)
                    || !form.get("scope").is_some_and(|scope| {
                        scope.contains("offline_access") && scope.contains("si:owner")
                    })
                {
                    problems.push(format!("device code form: {form:?}"));
                }
                Reply::json(
                    200,
                    json!({
                        "device_code": "device-secret",
                        "user_code": "ABCD-EFGH",
                        "verification_uri_complete": "https://console.slashinfra.com/device?user_code=ABCD-EFGH",
                        "expires_in": 1800,
                        "interval": 1,
                    }),
                )
            }
            ("POST", "/oauth2/token") => {
                let form = req.form();
                if form.get("grant_type").map(String::as_str)
                    != Some("urn:ietf:params:oauth:grant-type:device_code")
                    || form.get("device_code").map(String::as_str) != Some("device-secret")
                    || form.get("client_id").map(String::as_str) != Some("si")
                {
                    problems.push(format!("device token form: {form:?}"));
                }
                if polls_handler.fetch_add(1, Ordering::SeqCst) == 0 {
                    Reply::json(400, json!({"error": "authorization_pending"}))
                } else {
                    Reply::json(
                        200,
                        json!({
                            "access_token": "access-1",
                            "token_type": "Bearer",
                            "expires_in": 900,
                            "refresh_token": "refresh-1",
                        }),
                    )
                }
            }
            ("GET", "/whoami") => {
                if req.header("authorization") != Some("Bearer access-1") {
                    problems.push(format!(
                        "whoami authorization: {:?}",
                        req.header("authorization")
                    ));
                }
                Reply::json(
                    200,
                    json!({"org": "org-test", "org_name": "acme", "email": "ana@example.com", "role": "owner"}),
                )
            }
            _ => {
                problems.push(format!("unexpected request {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    let mut command = si_command(&directory, &server.base);
    command
        .env("PATH", home_handler.display().to_string())
        .env("SI_TEST_LOGIN_POLL_MS", "20");
    let (status, stderr, stdout) = run_in_pty(command, &["login"])?;
    assert_eq!(status, 0, "stderr: {stderr}");
    assert!(
        stdout.is_empty(),
        "stdout: {}",
        String::from_utf8_lossy(&stdout)
    );
    assert!(
        stderr.replace("\r\n", "\n").contains(
            "To sign in or create an account, open one link:\n  GitHub  https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github\n  Email   https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email\nCheck that the page shows ABCD-EFGH."
        ),
        "{stderr}"
    );
    assert!(stderr.contains("Waiting for the approval..."), "{stderr}");
    assert!(
        stderr.contains("logged in as ana@example.com (org acme)"),
        "{stderr}"
    );
    let deadline = std::time::Instant::now() + Duration::from_secs(3);
    while !marker.exists() && std::time::Instant::now() < deadline {
        thread::sleep(Duration::from_millis(10));
    }
    assert!(marker.exists(), "browser was not opened; stderr: {stderr}");
    assert_eq!(
        std::fs::read_to_string(&marker)?,
        "https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github"
    );
    assert_eq!(
        std::fs::metadata(&credentials)?.permissions().mode() & 0o777,
        0o600
    );
    assert_eq!(
        std::fs::metadata(&directory)?.permissions().mode() & 0o777,
        0o700
    );
    let saved = parse_json(&std::fs::read(&credentials)?);
    assert_eq!(saved["issuer"], server.base);
    assert_eq!(
        saved["token_endpoint"],
        format!("{}/oauth2/token", server.base)
    );
    assert_eq!(
        saved["revocation_endpoint"],
        format!("{}/oauth2/revoke", server.base)
    );
    assert_eq!(saved["api_url"], server.base);
    let login_id = saved["login_id"].as_str().ok_or("login_id")?;
    assert_eq!(login_id.len(), 32);
    assert!(login_id.chars().all(|c| c.is_ascii_hexdigit()));
    assert!(saved.get("access_token").is_none());
    assert_eq!(saved["refresh_token"], "refresh-1");
    assert_eq!(saved["email"], "ana@example.com");
    assert_eq!(saved["org"], "acme");
    assert_eq!(saved["role"], "owner");
    assert!(saved.get("pending").is_none());
    let cache = parse_json(&std::fs::read(cache_path(&directory))?);
    assert_eq!(
        cache["entries"][format!("{}|login:{login_id}", server.base)]["api_token"]["access_token"],
        "access-1"
    );
    // The old config key is gone from the config file.
    let config: Value = serde_json::from_slice(&std::fs::read(directory.join("config.json"))?)?;
    assert!(config.get("key").is_none());
    assert_eq!(config["api_url"], server.base);
    server.assert_clean();
    Ok(())
}
