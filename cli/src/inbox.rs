use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Inbox, Telegram},
    json::{text, timestamp, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::io::{self, IsTerminal};

/// Runs `si svm inbox`: shows the inbox of an SVM or changes it.
pub(super) fn run(
    svm: Option<&str>,
    command: Option<&Inbox>,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let connection = Connection::api(project)?;
    match command {
        None => {
            let svm = connection.reference(svm)?;
            let body = current(&connection, &svm)?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("address:  {}", text(&body, "address"));
                println!("enabled:  {}", yes_no(&body));
                println!("senders:  {}", senders_text(&body));
                println!("webhook:  {}", webhook(&body));
            }
        }
        Some(Inbox::Enable { svm }) => {
            let svm = connection.reference(svm.as_deref())?;
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &connection.scoped(&path(&svm)),
                    &json!({ "enabled": true }),
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("inbox enabled: {}", text(&body, "address"));
            }
        }
        Some(Inbox::Disable { svm }) => {
            let svm = connection.reference(svm.as_deref())?;
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &connection.scoped(&path(&svm)),
                    &json!({ "enabled": false }),
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!(
                    "inbox disabled; mail to {} is rejected",
                    text(&body, "address")
                );
            }
        }
        Some(Inbox::Senders { svm, none, allow }) => {
            let svm = connection.reference(svm.as_deref())?;
            let current = current(&connection, &svm)?;
            let enabled = current
                .get("enabled")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let senders = if *none {
                json!([])
            } else if allow.is_empty() {
                Value::Null
            } else {
                json!(allow)
            };
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &connection.scoped(&path(&svm)),
                    &json!({ "enabled": enabled, "allowed_senders": senders }),
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("senders:  {}", senders_text(&body));
            }
        }
        Some(Inbox::Wake { svm, state }) => {
            let svm = connection.reference(svm.as_deref())?;
            let current = current(&connection, &svm)?;
            let enabled = current
                .get("enabled")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &connection.scoped(&path(&svm)),
                    &json!({ "enabled": enabled, "wake": state == "on" }),
                )?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else if body.get("wake").and_then(Value::as_bool) == Some(true) {
                println!("wake on");
            } else {
                println!("wake off");
            }
        }
        Some(Inbox::Webhook { svm, url, remove }) => {
            let svm = connection.reference(svm.as_deref())?;
            if url.is_none() && !remove {
                return Err(usage(
                    "give a webhook URL, or --remove; run si svm inbox --help",
                ));
            }
            let current = current(&connection, &svm)?;
            let enabled = current
                .get("enabled")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let body = if *remove {
                json!({ "enabled": enabled, "webhook_url": null })
            } else {
                json!({ "enabled": enabled, "webhook_url": url })
            };
            let body: Value = connection
                .checked_json(Method::PUT, &connection.scoped(&path(&svm)), &body)?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else if *remove {
                println!("webhook removed");
            } else {
                println!("webhook: {}", text(&body, "webhook_url"));
                if let Some(secret) = body.get("webhook_secret").and_then(Value::as_str) {
                    println!("secret:  {secret} (shown once; store it now)");
                }
            }
        }
        Some(Inbox::Telegram { svm, command }) => {
            telegram(&connection, svm.as_deref(), command, json_output)?;
        }
    }
    Ok(0)
}

/// The Telegram bot of an SVM: connect it, disconnect it, pair a user or set the allowed users.
fn telegram(
    connection: &Connection,
    svm: Option<&str>,
    command: &Telegram,
    json_output: bool,
) -> Result<()> {
    let reference = connection.reference(svm)?;
    let telegram = format!("/svms/{}/inbox/telegram", encode(&reference));
    match command {
        Telegram::Connect { token_file } => {
            let token = read_token(token_file.as_deref())?;
            let body: Value = auth::checked(
                connection.send_json(
                    Method::PUT,
                    &connection.scoped(&telegram),
                    &json!({ "bot_token": token }),
                )?,
                "run si svm inbox --help",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                let code = text(&body, "pair_code");
                println!("bot:        @{}", text(&body, "bot_username"));
                println!("pair code:  {code}");
                println!("send /start {code} to the bot within ten minutes");
            }
        }
        Telegram::Disconnect => {
            auth::checked(
                connection.send(Method::DELETE, &connection.scoped(&telegram), vec![])?,
                "run si svm inbox --help",
            )?;
            if json_output {
                write_json(&json!({ "disconnected": true }))?;
            } else {
                eprintln!("telegram disconnected");
            }
        }
        Telegram::Pair => {
            let body: Value = auth::checked(
                connection.send(
                    Method::POST,
                    &connection.scoped(&format!("{telegram}/pair")),
                    vec![],
                )?,
                "run si svm inbox --help",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("pair code: {}", text(&body, "pair_code"));
                println!(
                    "expires:   {}",
                    timestamp(body.get("expires_ms").and_then(Value::as_i64).unwrap_or(0))
                );
            }
        }
        Telegram::Users { ids } => {
            let body: Value = auth::checked(
                connection.send_json(
                    Method::PUT,
                    &connection.scoped(&format!("{telegram}/users")),
                    &json!({ "allowed_users": ids }),
                )?,
                "run si svm inbox --help",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("users: {}", users_text(&body));
            }
        }
    }
    Ok(())
}

/// The token of `si svm inbox telegram connect`: a file, or standard input. It is never a command-line argument.
fn read_token(file: Option<&str>) -> Result<String> {
    let token = match file {
        Some("-") | None => {
            if io::stdin().is_terminal() {
                return Err(usage(
                    "pipe the bot token into standard input, or use --token-file; it is never a command-line argument:\n  si svm inbox telegram connect --token-file ~/.telegram-token",
                ));
            }
            crate::read_stdin()?
        }
        Some(path) => std::fs::read_to_string(path)
            .map_err(|error| format!("cannot read the token file {path}: {error}"))?,
    };
    let token = token.trim().to_string();
    if token.is_empty() {
        return Err(usage("the bot token is empty"));
    }
    Ok(token)
}

/// The allowed users as one line: `none` or the ids.
fn users_text(body: &Value) -> String {
    match body.get("allowed_users") {
        Some(Value::Array(users)) if users.is_empty() => "none".into(),
        Some(Value::Array(users)) => users
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", "),
        _ => "none".into(),
    }
}

/// The inbox settings of one SVM.
fn current(connection: &Connection, svm: &str) -> Result<Value> {
    connection
        .checked(Method::GET, &connection.scoped(&path(svm)), vec![])?
        .body_json()
}

fn path(svm: &str) -> String {
    format!("/svms/{}/inbox", crate::client::encode(svm))
}

fn yes_no(body: &Value) -> &'static str {
    if body["enabled"].as_bool() == Some(true) {
        "yes"
    } else {
        "no"
    }
}

/// The sender rule as one line: `any`, `none`, or its exact addresses.
fn senders_text(body: &Value) -> String {
    match body.get("allowed_senders") {
        Some(Value::Array(senders)) if senders.is_empty() => "none".into(),
        Some(Value::Array(senders)) => senders
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(", "),
        _ => "any".into(),
    }
}

fn webhook(body: &Value) -> String {
    body.get("webhook_url")
        .and_then(Value::as_str)
        .unwrap_or("-")
        .into()
}
