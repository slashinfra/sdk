use crate::auth::JsonBody;
use crate::{
    Result, auth,
    client::{Connection, encode},
    commands::{Inbox, MessageInput, Telegram},
    json::{field, rfc3339_ms, table, text, write_json},
    usage,
};
use reqwest::Method;
use serde_json::{Value, json};
use std::io::{self, IsTerminal, Read};
use std::path::PathBuf;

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
            let reference = connection.target_reference(svm)?;
            let inside = connection.inside_svm()?;
            let endpoint = connection.svm_endpoint(&reference, "");
            let record: Value = connection
                .checked(Method::GET, &endpoint, vec![])?
                .body_json()?;
            let empty = Value::Null;
            let inbox = record.get("inbox").unwrap_or(&empty);
            let name = record
                .get("name")
                .and_then(Value::as_str)
                .filter(|name| !name.is_empty())
                .or_else(|| record.get("id").and_then(Value::as_str))
                .unwrap_or(reference.as_str());
            let enabled = inbox.get("enabled").and_then(Value::as_bool) == Some(true);
            if json_output {
                let body = json!({
                    "svm": name,
                    "address": inbox.get("address").cloned().unwrap_or(Value::Null),
                    "enabled": inbox.get("enabled").cloned().unwrap_or(Value::Null),
                    "allowed_senders": inbox.get("allowed_senders").cloned().unwrap_or(Value::Null),
                    "wake": inbox.get("wake").cloned().unwrap_or(Value::Null),
                    "webhook_url": inbox.get("webhook_url").cloned().unwrap_or(Value::Null),
                    "telegram": inbox.get("telegram").cloned().unwrap_or(Value::Null),
                    "new": inbox.get("new").cloned().unwrap_or(Value::Null),
                });
                write_json(&body)?;
            } else {
                println!("{:<10}{}", "address", text(inbox, "address"));
                println!("{:<10}{}", "email", if enabled { "on" } else { "off" });
                println!("{:<10}{}", "senders", senders_text(inbox));
                println!(
                    "{:<10}{}",
                    "wake",
                    if inbox.get("wake").and_then(Value::as_bool) == Some(true) {
                        "on"
                    } else {
                        "off"
                    }
                );
                println!(
                    "{:<10}{}",
                    "webhook",
                    inbox
                        .get("webhook_url")
                        .and_then(Value::as_str)
                        .unwrap_or("none")
                );
                println!("{:<10}{}", "telegram", telegram_text(inbox));
                println!(
                    "{:<10}{}",
                    "new",
                    inbox
                        .get("new")
                        .and_then(Value::as_u64)
                        .map_or_else(|| "-".into(), |count| count.to_string())
                );
                if !enabled {
                    let enable = if inside && svm.is_none() {
                        "si svm inbox enable".to_owned()
                    } else {
                        format!("si svm inbox enable {name}")
                    };
                    println!("email is off; turn it on: {enable}");
                }
            }
        }
        Some(Inbox::Ls { svm, all, limit }) => {
            let reference = connection.target_reference(svm.as_deref())?;
            let path =
                connection.svm_endpoint(&reference, &format!("/messages?all={all}&limit={limit}"));
            let body: Value = connection
                .checked(Method::GET, &path, vec![])?
                .body_json()?;
            let messages = body
                .get("messages")
                .and_then(Value::as_array)
                .ok_or("the API did not return a message list")?;
            if json_output {
                write_json(&Value::Array(messages.clone()))?;
            } else if !messages.is_empty() {
                table(
                    &["ID", "CHANNEL", "FROM", "SUBJECT", "RECEIVED"],
                    messages
                        .iter()
                        .map(|message| {
                            vec![
                                text(message, "id"),
                                text(message, "channel"),
                                text(message, "sender"),
                                subject_text(message),
                                message_time(message),
                            ]
                        })
                        .collect(),
                )?;
            }
        }
        Some(Inbox::Read { svm, id }) => {
            let rest = id.iter().cloned().collect::<Vec<_>>();
            let (target, ids) = parse_message_target("read", svm.as_deref(), &rest, false)?;
            let reference = connection.target_reference(target.as_deref())?;
            let id = single_id(&ids, "read")?;
            let path = connection.svm_endpoint(&reference, &format!("/messages/{}", encode(&id)));
            let message: Value = connection
                .checked(Method::GET, &path, vec![])?
                .body_json()?;
            if json_output {
                write_json(&message)?;
            } else {
                print_envelope(&message);
            }
        }
        Some(Inbox::Get { svm, id, dir }) => {
            let rest = id.iter().cloned().collect::<Vec<_>>();
            let (target, ids) = parse_message_target("get", svm.as_deref(), &rest, false)?;
            let reference = connection.target_reference(target.as_deref())?;
            let id = single_id(&ids, "get")?;
            let envelope_path =
                connection.svm_endpoint(&reference, &format!("/messages/{}", encode(&id)));
            let envelope: Value = connection
                .checked(Method::GET, &envelope_path, vec![])?
                .body_json()?;
            let directory = match dir {
                Some(path) => PathBuf::from(path),
                None => PathBuf::from(format!("./{id}/")),
            };
            std::fs::create_dir_all(&directory)
                .map_err(|error| format!("cannot create {}: {error}", directory.display()))?;
            let raw_name = if text(&envelope, "channel") == "email" {
                format!("{id}.eml")
            } else {
                format!("{id}.json")
            };
            let raw_path = directory.join(raw_name);
            let raw_endpoint =
                connection.svm_endpoint(&reference, &format!("/messages/{}/raw", encode(&id)));
            let raw_response = connection.checked(Method::GET, &raw_endpoint, vec![])?;
            std::fs::write(&raw_path, read_bytes(raw_response)?)
                .map_err(|error| format!("cannot write {}: {error}", raw_path.display()))?;
            let mut files = vec![raw_path.display().to_string()];
            if let Some(attachments) = envelope.get("attachments").and_then(Value::as_array) {
                let saved = attachments
                    .iter()
                    .map(|attachment| -> Result<String> {
                        let index = attachment
                            .get("index")
                            .and_then(Value::as_u64)
                            .ok_or("the API did not return an attachment index")?;
                        let name = attachment
                            .get("name")
                            .and_then(Value::as_str)
                            .unwrap_or("attachment");
                        let target_path = directory.join(format!("{index}-{}", safe_name(name)));
                        let attachment_endpoint = connection.svm_endpoint(
                            &reference,
                            &format!("/messages/{}/attachments/{index}", encode(&id)),
                        );
                        let response =
                            connection.checked(Method::GET, &attachment_endpoint, vec![])?;
                        std::fs::write(&target_path, read_bytes(response)?).map_err(|error| {
                            format!("cannot write {}: {error}", target_path.display())
                        })?;
                        Ok(target_path.display().to_string())
                    })
                    .collect::<Result<Vec<_>>>()?;
                files.extend(saved);
            }
            if json_output {
                write_json(&json!({
                    "id": id,
                    "dir": directory.display().to_string(),
                    "files": files,
                }))?;
            } else {
                for file in files {
                    println!("{file}");
                }
            }
        }
        Some(Inbox::Ack { svm, ids }) => {
            let (target, ids) = parse_message_target("ack", svm.as_deref(), ids, true)?;
            let reference = connection.target_reference(target.as_deref())?;
            let acked = ids
                .iter()
                .map(|id| -> Result<String> {
                    let path = connection
                        .svm_endpoint(&reference, &format!("/messages/{}/ack", encode(id)));
                    connection.checked(Method::POST, &path, vec![])?;
                    Ok(id.clone())
                })
                .collect::<Result<Vec<_>>>()?;
            if json_output {
                write_json(&json!({ "acked": acked }))?;
            }
        }
        Some(Inbox::Reply { svm, id, input }) => {
            let rest = id.iter().cloned().collect::<Vec<_>>();
            let (target, ids) = parse_message_target("reply", svm.as_deref(), &rest, false)?;
            let reference = connection.target_reference(target.as_deref())?;
            let id = single_id(&ids, "reply")?;
            let body = json!({ "text": text_of(input)? });
            let path =
                connection.svm_endpoint(&reference, &format!("/messages/{}/reply", encode(&id)));
            connection.checked_json(Method::POST, &path, &body)?;
            if json_output {
                write_json(&json!({ "replied": id }))?;
            }
        }
        Some(Inbox::Send {
            svm,
            input,
            subject,
        }) => {
            let body = message_body(&text_of(input)?, subject.as_deref());
            let path = if svm == "self" {
                "/svms/self/messages".to_owned()
            } else {
                connection.scoped(&format!("/svms/{}/messages", encode(svm)))
            };
            let answer: Value = connection
                .checked_json(Method::POST, &path, &body)?
                .body_json()?;
            if json_output {
                write_json(&answer)?;
            } else {
                let id = answer
                    .get("id")
                    .and_then(Value::as_str)
                    .ok_or("the API did not return a message id")?;
                println!("{id}");
            }
        }
        Some(Inbox::Enable { svm }) => {
            let svm = connection.target_reference(svm.as_deref())?;
            let endpoint = connection.svm_endpoint(&svm, "/inbox");
            let body: Value = connection
                .checked_json(Method::PUT, &endpoint, &json!({ "enabled": true }))?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("inbox enabled: {}", text(&body, "address"));
            }
        }
        Some(Inbox::Disable { svm }) => {
            let svm = connection.target_reference(svm.as_deref())?;
            let endpoint = connection.svm_endpoint(&svm, "/inbox");
            let body: Value = connection
                .checked_json(Method::PUT, &endpoint, &json!({ "enabled": false }))?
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
            let svm = connection.target_reference(svm.as_deref())?;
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
            let endpoint = connection.svm_endpoint(&svm, "/inbox");
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &endpoint,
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
            let svm = connection.target_reference(svm.as_deref())?;
            let current = current(&connection, &svm)?;
            let enabled = current
                .get("enabled")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let endpoint = connection.svm_endpoint(&svm, "/inbox");
            let body: Value = connection
                .checked_json(
                    Method::PUT,
                    &endpoint,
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
        Some(Inbox::Webhook {
            svm,
            url,
            remove,
            rotate,
        }) => {
            let svm = connection.target_reference(svm.as_deref())?;
            if *rotate {
                let endpoint = connection.svm_endpoint(&svm, "/inbox/webhook/rotate");
                let body: Value = auth::checked(
                    connection.send(Method::POST, &endpoint, vec![])?,
                    "run si svm inbox --help",
                )?
                .body_json()?;
                if json_output {
                    write_json(&body)?;
                } else {
                    print_webhook(&body, false);
                }
                return Ok(0);
            }
            if url.is_none() && !remove {
                return Err(usage(
                    "give a webhook URL, --rotate or --remove; run si svm inbox --help",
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
            let endpoint = connection.svm_endpoint(&svm, "/inbox");
            let body: Value = connection
                .checked_json(Method::PUT, &endpoint, &body)?
                .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                print_webhook(&body, *remove);
            }
        }
        Some(Inbox::Telegram { svm, command }) => {
            telegram(&connection, svm.as_deref(), command, json_output)?;
        }
    }
    Ok(0)
}

/// Parses the `[SVM] <ID>...` positionals: a message id is an id, else the first value is the SVM.
fn parse_message_target(
    command: &str,
    first: Option<&str>,
    rest: &[String],
    multiple: bool,
) -> Result<(Option<String>, Vec<String>)> {
    let values = first
        .into_iter()
        .map(str::to_owned)
        .chain(rest.iter().cloned())
        .collect::<Vec<_>>();
    let Some((head, tail)) = values.split_first() else {
        return Err(usage(format!(
            "name a message id; run si svm inbox {command} --help"
        )));
    };
    if is_message_id(head) {
        if !multiple && !tail.is_empty() {
            return Err(usage(format!(
                "unexpected argument; run si svm inbox {command} --help"
            )));
        }
        Ok((None, values))
    } else if tail.is_empty() {
        Err(usage(format!(
            "name a message id for SVM {head}; run si svm inbox {command} --help"
        )))
    } else if !multiple && tail.len() > 1 {
        Err(usage(format!(
            "unexpected argument; run si svm inbox {command} --help"
        )))
    } else {
        Ok((Some(head.clone()), tail.to_vec()))
    }
}

fn is_message_id(value: &str) -> bool {
    value.len() == 26
        && value
            .bytes()
            .all(|byte| b"0123456789ABCDEFGHJKMNPQRSTVWXYZ".contains(&byte))
}

fn single_id(ids: &[String], command: &str) -> Result<String> {
    match ids {
        [id] => Ok(id.clone()),
        _ => Err(usage(format!(
            "name one message id; run si svm inbox {command} --help"
        ))),
    }
}

fn subject_text(message: &Value) -> String {
    let subject = message
        .get("subject")
        .and_then(Value::as_str)
        .unwrap_or("(no subject)");
    if subject.chars().count() <= 60 {
        subject.to_owned()
    } else {
        let mut cut = subject.chars().take(59).collect::<String>();
        cut.push('…');
        cut
    }
}

fn subject_or_placeholder(message: &Value) -> String {
    message
        .get("subject")
        .and_then(Value::as_str)
        .unwrap_or("(no subject)")
        .to_owned()
}

fn message_time(message: &Value) -> String {
    message
        .get("received_at")
        .and_then(Value::as_i64)
        .map_or_else(|| "-".into(), rfc3339_ms)
}

fn print_envelope(message: &Value) {
    let sender = match message.get("sender_name").and_then(Value::as_str) {
        Some(name) => format!("{name} <{}>", text(message, "sender")),
        None => text(message, "sender"),
    };
    let recipients = message
        .get("recipients")
        .and_then(Value::as_array)
        .map_or_default(|recipients| {
            recipients
                .iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join(", ")
        });
    println!("From: {sender}");
    println!("To: {recipients}");
    println!("Date: {}", message_time(message));
    println!("Subject: {}", subject_or_placeholder(message));
    println!("Channel: {}", text(message, "channel"));
    if let Some(tag) = message.get("tag").and_then(Value::as_str) {
        println!("Tag: {tag}");
    }
    println!("ID: {}", text(message, "id"));
    if let Some(attachments) = message.get("attachments").and_then(Value::as_array) {
        for attachment in attachments {
            let size = attachment
                .get("size")
                .and_then(Value::as_u64)
                .map_or_else(|| "-".into(), |size| size.to_string());
            let index = attachment
                .get("index")
                .and_then(Value::as_u64)
                .map_or_else(|| "-".into(), |index| index.to_string());
            println!(
                "Attachment: {} ({}, {size} bytes) #{index}",
                text(attachment, "name"),
                text(attachment, "type")
            );
        }
    }
    println!();
    if let Some(text) = message.get("text").and_then(Value::as_str) {
        println!("{text}");
    } else if let Some(html) = message.get("html").and_then(Value::as_str) {
        println!("{html}");
    }
}

fn safe_name(name: &str) -> String {
    let file = std::path::Path::new(name)
        .file_name()
        .map_or_default(|file| file.to_string_lossy().into_owned());
    if file.is_empty() || file == "." || file == ".." || file.contains('\0') {
        "attachment".into()
    } else {
        file
    }
}

fn read_bytes(mut response: crate::timing::Response) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    response.read_to_end(&mut bytes)?;
    Ok(bytes)
}

fn message_body(text: &str, subject: Option<&str>) -> Value {
    let mut body = json!({ "text": text });
    if let Some(subject) = subject {
        field(&mut body, "subject", json!(subject));
    }
    body
}

fn text_of(input: &MessageInput) -> Result<String> {
    if let Some(text) = &input.text {
        return Ok(text.clone());
    }
    let Some(file) = &input.file else {
        return Err(usage("give --text or --file; run si svm inbox --help"));
    };
    if file == "-" {
        crate::read_stdin()
    } else {
        std::fs::read_to_string(file).map_err(|error| format!("cannot read {file}: {error}").into())
    }
}

/// The Telegram bot of an SVM: connect it, disconnect it, pair a user or set the allowed users.
fn telegram(
    connection: &Connection,
    svm: Option<&str>,
    command: &Telegram,
    json_output: bool,
) -> Result<()> {
    let reference = connection.target_reference(svm)?;
    let telegram = connection.svm_endpoint(&reference, "/inbox/telegram");
    match command {
        Telegram::Connect { token_file } => {
            let token = read_token(token_file.as_deref())?;
            let body: Value = auth::checked(
                connection.send_json(Method::PUT, &telegram, &json!({ "bot_token": token }))?,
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
                connection.send(Method::DELETE, &telegram, vec![])?,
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
                connection.send(Method::POST, &format!("{telegram}/pair"), vec![])?,
                "run si svm inbox --help",
            )?
            .body_json()?;
            if json_output {
                write_json(&body)?;
            } else {
                println!("pair code: {}", text(&body, "pair_code"));
                println!(
                    "expires:   {}",
                    crate::json::timestamp(
                        body.get("expires_ms").and_then(Value::as_i64).unwrap_or(0)
                    )
                );
            }
        }
        Telegram::Users { ids } => {
            let body: Value = auth::checked(
                connection.send_json(
                    Method::PUT,
                    &connection.svm_endpoint(&reference, "/inbox/telegram/users"),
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
    let endpoint = connection.svm_endpoint(svm, "/inbox");
    connection
        .checked(Method::GET, &endpoint, vec![])?
        .body_json()
}

fn print_webhook(body: &Value, removed: bool) {
    if removed {
        println!("webhook removed");
    } else {
        println!("webhook: {}", text(body, "webhook_url"));
        if let Some(secret) = body.get("webhook_secret").and_then(Value::as_str) {
            println!("secret:  {secret} (shown once; store it now)");
        }
    }
}

/// The sender rule as one line: `any`, `none`, or its exact addresses.
pub(super) fn senders_text(body: &Value) -> String {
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

/// Whether a Telegram bot is connected to the inbox.
pub(super) fn telegram_text(inbox: &Value) -> &'static str {
    if inbox
        .get("telegram")
        .and_then(|telegram| telegram.get("connected"))
        .and_then(Value::as_bool)
        == Some(true)
    {
        "connected"
    } else {
        "not connected"
    }
}
