#[path = "common/support.rs"]
mod common;
#[path = "common/process.rs"]
mod process;

use common::{FakeServer, Reply, Result, discovery, parse_json};
use process::run_si;
use serde_json::json;
use std::sync::Arc;

const KEY: &str = "si_key_abcdefghijklmnopqrst.secret-value";

fn server() -> (FakeServer, Arc<std::sync::Mutex<Vec<serde_json::Value>>>) {
    let bodies = Arc::new(std::sync::Mutex::new(Vec::new()));
    let bodies_handler = Arc::clone(&bodies);
    let server = FakeServer::start(move |req, base, problems| {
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
            ("POST", "/svms") => {
                bodies_handler
                    .lock()
                    .expect("bodies")
                    .push(parse_json(&req.body));
                Reply::json(201, json!({"id": "aaaaaaaaaa"}))
            }
            _ => {
                problems.push(format!("unexpected {} {}", req.method, req.path));
                Reply::empty(404)
            }
        }
    });
    (server, bodies)
}

#[test]
fn create_takes_repeated_labels_and_keeps_them_on_a_fork() -> Result<()> {
    let home = tempfile::tempdir()?;
    let (server, bodies) = server();
    let envs = [("SI_API_KEY", KEY), ("SI_UPDATE_CHECK", "0")];
    let created = run_si(
        home.path(),
        &server.base,
        &[
            "svm",
            "create",
            "--label",
            "app=web",
            "--label",
            "tier=api=1",
        ],
        &envs,
    )?;
    assert_eq!(created.status.code(), Some(0));
    let forked = run_si(
        home.path(),
        &server.base,
        &["svm", "create", "--fork", "web", "--label", "role=worker"],
        &envs,
    )?;
    assert_eq!(forked.status.code(), Some(0));
    let bodies = bodies.lock().expect("bodies");
    assert_eq!(bodies[0]["labels"], json!({"app": "web", "tier": "api=1"}));
    assert_eq!(bodies[1]["fork_of"], "web");
    assert_eq!(bodies[1]["labels"], json!({"role": "worker"}));
    server.assert_clean();
    Ok(())
}

#[test]
fn create_label_rejects_a_bad_pair_before_any_request() -> Result<()> {
    let home = tempfile::tempdir()?;
    let (server, bodies) = server();
    let envs = [("SI_API_KEY", KEY)];
    let broken = run_si(
        home.path(),
        &server.base,
        &["svm", "create", "--label", "broken"],
        &envs,
    )?;
    assert_eq!(broken.status.code(), Some(2));
    assert!(
        String::from_utf8(broken.stderr)?
            .contains("--label takes KEY=VALUE; run si svm create --help")
    );
    let empty = run_si(
        home.path(),
        &server.base,
        &["svm", "create", "--label", "=value"],
        &envs,
    )?;
    assert_eq!(empty.status.code(), Some(2));
    assert!(String::from_utf8(empty.stderr)?.contains("non-empty KEY"));
    assert!(server.requests().is_empty());
    assert!(bodies.lock().expect("bodies").is_empty());
    server.assert_clean();
    Ok(())
}
