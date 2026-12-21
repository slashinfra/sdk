#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{
    FakeServer, Reply, Result, cache_path, check_bearer, credentials_path, discovery, now_seconds,
    parse_json, rfc3339, si_command, write_credentials,
};
use process::{run_in_pty, run_si};

use serde_json::{Value, json};
use std::os::unix::fs::PermissionsExt;
use std::sync::{
    Arc,
    atomic::{AtomicBool, AtomicUsize, Ordering},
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

#[test]
fn agent_login_handoff_pending_still_waiting_and_approved() -> Result<()> {
    for json_output in [false, true] {
        let home = tempfile::tempdir()?;
        let directory = home.path();
        let credentials = credentials_path(directory);
        let polls = Arc::new(AtomicUsize::new(0));
        let polls_handler = Arc::clone(&polls);
        let approved = Arc::new(AtomicBool::new(false));
        let approved_handler = Arc::clone(&approved);
        let server = FakeServer::start(move |req, base, problems| {
            if let Some(reply) = discovery(req, base) {
                return reply;
            }
            check_bearer(req, problems);
            match (
                req.method.as_str(),
                req.path.split('?').next().unwrap_or(req.path.as_str()),
            ) {
                ("POST", "/device/code") => Reply::json(
                    200,
                    json!({
                        "device_code": "device-secret",
                        "user_code": "ABCD-EFGH",
                        "verification_uri_complete": "https://console.slashinfra.com/device?user_code=ABCD-EFGH",
                        "expires_in": 1800,
                        "interval": 1,
                    }),
                ),
                ("POST", "/oauth2/token") => {
                    let form = req.form();
                    if form.get("device_code").map(String::as_str) != Some("device-secret") {
                        problems.push(format!("device token form: {form:?}"));
                    }
                    if approved_handler.load(Ordering::SeqCst) {
                        Reply::json(
                            200,
                            json!({
                                "access_token": "access-1",
                                "token_type": "Bearer",
                                "expires_in": 900,
                                "refresh_token": "refresh-1",
                            }),
                        )
                    } else {
                        polls_handler.fetch_add(1, Ordering::SeqCst);
                        Reply::json(400, json!({"error": "authorization_pending"}))
                    }
                }
                ("GET", "/whoami") => Reply::json(
                    200,
                    json!({"org": "org-test", "org_name": "acme", "email": "ana@example.com", "role": "owner"}),
                ),
                _ => {
                    problems.push(format!("unexpected {} {}", req.method, req.path));
                    Reply::empty(404)
                }
            }
        });
        let args: Vec<&str> = if json_output {
            vec!["--json", "login"]
        } else {
            vec!["login"]
        };
        let first = run_si(
            directory,
            &server.base,
            &args,
            &[("SI_TEST_LOGIN_POLL_MS", "20")],
        )?;
        assert_eq!(first.status.code(), Some(75));
        if json_output {
            assert!(
                first.stderr.is_empty(),
                "{}",
                String::from_utf8_lossy(&first.stderr)
            );
            assert_eq!(
                parse_json(&first.stdout),
                json!({
                    "status": "pending",
                    "user_code": "ABCD-EFGH",
                    "links": {
                        "github": "https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github",
                        "email": "https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email",
                    },
                })
            );
        } else {
            assert_eq!(first.stdout, b"");
            assert_eq!(
                String::from_utf8(first.stderr)?,
                "To sign in or create an account, open one link:\n  GitHub  https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github\n  Email   https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email\nCheck that the page shows ABCD-EFGH.\n"
            );
        }
        let pending_file = parse_json(&std::fs::read(&credentials)?);
        assert_eq!(pending_file["pending"]["device_code"], "device-secret");
        assert_eq!(pending_file["pending"]["user_code"], "ABCD-EFGH");
        assert_eq!(
            pending_file["pending"]["verification_uri_complete"],
            "https://console.slashinfra.com/device?user_code=ABCD-EFGH"
        );
        assert_eq!(pending_file["pending"]["interval"], 1);
        assert!(pending_file["pending"]["expires_at"].as_str().is_some());
        assert!(pending_file.get("access_token").is_none());
        assert_eq!(
            std::fs::metadata(&credentials)?.permissions().mode() & 0o777,
            0o600
        );

        // A rerun while still pending waits the window and exits 75 with the still-waiting text.
        let waiting = run_si(
            directory,
            &server.base,
            &args,
            &[
                ("SI_TEST_LOGIN_POLL_MS", "20"),
                ("SI_TEST_LOGIN_WINDOW_MS", "60"),
            ],
        )?;
        assert_eq!(waiting.status.code(), Some(75));
        if json_output {
            assert!(
                waiting.stderr.is_empty(),
                "{}",
                String::from_utf8_lossy(&waiting.stderr)
            );
            assert_eq!(
                parse_json(&waiting.stdout),
                json!({
                    "status": "pending",
                    "user_code": "ABCD-EFGH",
                    "links": {
                        "github": "https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github",
                        "email": "https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email",
                    },
                })
            );
        } else {
            assert_eq!(waiting.stdout, b"");
            assert_eq!(
                String::from_utf8(waiting.stderr)?,
                "To sign in or create an account, open one link:\n  GitHub  https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=github\n  Email   https://console.slashinfra.com/device?user_code=ABCD-EFGH&via=email\nCheck that the page shows ABCD-EFGH.\n"
            );
        }
        assert!(polls.load(Ordering::SeqCst) >= 1);

        // Approval on a later rerun saves the tokens and clears pending.
        approved.store(true, Ordering::SeqCst);
        let done = run_si(
            directory,
            &server.base,
            &args,
            &[("SI_TEST_LOGIN_POLL_MS", "20")],
        )?;
        assert_eq!(
            done.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&done.stderr)
        );
        if json_output {
            assert!(
                done.stderr.is_empty(),
                "{}",
                String::from_utf8_lossy(&done.stderr)
            );
            assert_eq!(
                parse_json(&done.stdout),
                json!({"status": "logged_in", "email": "ana@example.com", "org": "acme", "role": "owner"})
            );
        } else {
            assert_eq!(done.stdout, b"");
            assert_eq!(
                String::from_utf8(done.stderr)?,
                "logged in as ana@example.com (org acme)\n"
            );
        }
        let saved = parse_json(&std::fs::read(&credentials)?);
        let login_id = saved["login_id"].as_str().ok_or("login_id")?;
        let cache = parse_json(&std::fs::read(cache_path(directory))?);
        assert_eq!(
            cache["entries"][format!("{}|login:{login_id}", server.base)]["api_token"]["access_token"],
            "access-1"
        );
        assert_eq!(saved["refresh_token"], "refresh-1");
        assert!(saved.get("pending").is_none());
        assert_eq!(saved["email"], "ana@example.com");
        assert_eq!(saved["org"], "acme");
        assert_eq!(saved["role"], "owner");
        assert!(saved.get("svm_tokens").is_none());
        server.assert_clean();
    }
    Ok(())
}

#[test]
fn agent_login_denied_clears_pending_and_reports_access_denied() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials = credentials_path(directory);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        check_bearer(req, problems);
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/device/code") => Reply::json(
                200,
                json!({
                    "device_code": "device-secret",
                    "user_code": "ABCD-EFGH",
                    "verification_uri_complete": "https://console.slashinfra.com/device?user_code=ABCD-EFGH",
                    "expires_in": 1800,
                    "interval": 1,
                }),
            ),
            ("POST", "/oauth2/token") => Reply::json(400, json!({"error": "access_denied"})),
            _ => Reply::empty(404),
        }
    });
    let first = run_si(directory, &server.base, &["--json", "login"], &[])?;
    assert_eq!(first.status.code(), Some(75));
    let denied = run_si(
        directory,
        &server.base,
        &["--json", "login"],
        &[("SI_TEST_LOGIN_POLL_MS", "20")],
    )?;
    assert_eq!(denied.status.code(), Some(3));
    assert_eq!(denied.stdout, b"");
    assert_eq!(
        parse_json(&denied.stderr),
        json!({
            "error": "the user denied the login",
            "code": "access_denied",
            "fix": "run si login to ask again, then approve the code it shows",
            "next": "si login",
            "docs": "https://slashinfra.com/docs/reference/errors.md#access_denied"
        })
    );
    let saved = parse_json(&std::fs::read(&credentials)?);
    assert!(saved.get("pending").is_none());
    assert!(saved.get("access_token").is_none());
    assert!(saved.get("refresh_token").is_none());
    server.assert_clean();
    Ok(())
}

#[test]
fn agent_login_expired_pending_requests_a_new_code() -> Result<()> {
    let home = tempfile::tempdir()?;
    let directory = home.path();
    let credentials = credentials_path(directory);
    let codes = Arc::new(AtomicUsize::new(0));
    let codes_handler = Arc::clone(&codes);
    let server = FakeServer::start(move |req, base, problems| {
        if let Some(reply) = discovery(req, base) {
            return reply;
        }
        match (
            req.method.as_str(),
            req.path.split('?').next().unwrap_or(req.path.as_str()),
        ) {
            ("POST", "/device/code") => {
                let index = codes_handler.fetch_add(1, Ordering::SeqCst);
                Reply::json(
                    200,
                    json!({
                        "device_code": format!("device-{index}"),
                        "user_code": if index == 0 { "OLD0-CODE" } else { "NEW0-CODE" },
                        "verification_uri_complete": format!("https://console.slashinfra.com/device?user_code={}", if index == 0 { "OLD0-CODE" } else { "NEW0-CODE" }),
                        "expires_in": 1800,
                        "interval": 1,
                    }),
                )
            }
            ("POST", "/oauth2/token") => {
                check_bearer(req, problems);
                Reply::json(400, json!({"error": "authorization_pending"}))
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
        &["login"],
        &[("SI_TEST_LOGIN_POLL_MS", "20")],
    )?;
    assert_eq!(first.status.code(), Some(75));
    // Expire the pending code in the file.
    let mut saved = parse_json(&std::fs::read(&credentials)?);
    saved["pending"]["expires_at"] = json!(rfc3339(now_seconds() - 5));
    write_credentials(directory, &saved);
    let second = run_si(
        directory,
        &server.base,
        &["login"],
        &[("SI_TEST_LOGIN_POLL_MS", "20")],
    )?;
    assert_eq!(second.status.code(), Some(75));
    assert_eq!(second.stdout, b"");
    assert_eq!(
        String::from_utf8(second.stderr)?,
        "To sign in or create an account, open one link:\n  GitHub  https://console.slashinfra.com/device?user_code=NEW0-CODE&via=github\n  Email   https://console.slashinfra.com/device?user_code=NEW0-CODE&via=email\nCheck that the page shows NEW0-CODE.\n"
    );
    let refreshed = parse_json(&std::fs::read(&credentials)?);
    assert_eq!(refreshed["pending"]["device_code"], "device-1");
    assert_eq!(refreshed["pending"]["user_code"], "NEW0-CODE");
    assert_eq!(codes.load(Ordering::SeqCst), 2);
    server.assert_clean();
    Ok(())
}
