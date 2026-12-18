//! `si feedback`: one survey response to the team, with credentials removed before it leaves the machine.

use crate::{
    Result, config::read_config, environment::environment, json::write_json, telemetry, usage,
};
use serde_json::{Map, Value, json};
use std::time::Duration;

/// The `PostHog` API survey that collects `si feedback`.
const FEEDBACK_SURVEY_ID: &str = "01a27516-e0fd-0000-e7f2-6720cbc09cb9";
const FEEDBACK_QUESTION_ID: &str = "7f696537-cddf-4017-8b81-2d40a5e85ae4";
const FEEDBACK_QUESTION: &str =
    "Got feedback? Tell us what's on your mind – bugs, ideas, or anything else.";
const LIMIT: usize = 8 * 1024;
const TIMEOUT: Duration = Duration::from_secs(5);

pub(super) fn run(text: &str, as_json: bool) -> Result<u8> {
    let text = if text == "-" {
        crate::read_stdin()?
    } else {
        text.into()
    };
    let text = text.trim();
    if text.is_empty() {
        return Err(usage("feedback text is empty"));
    }
    if text.len() > LIMIT {
        return Err(usage("feedback is over 8 KiB; shorten it"));
    }
    let survey = survey_id()?;
    let distinct_id = match read_config() {
        Ok(config) if !config.telemetry_id.is_empty() => config.telemetry_id,
        Ok(_) | Err(_) => telemetry::uuid_v4()?,
    };
    let submission_id = telemetry::uuid_v4()?;
    let mut properties = survey_properties(text, &submission_id);
    properties.insert("$survey_id".into(), json!(survey));
    for (key, value) in telemetry::platform_properties() {
        properties.insert(key, value);
    }
    properties.insert("distinct_id".into(), json!(distinct_id));
    properties.insert("$process_person_profile".into(), json!(false));
    properties.insert("$geoip_disable".into(), json!(true));
    if let Err(error) = telemetry::post("survey sent", &properties, TIMEOUT) {
        return Err(format!("cannot send feedback: {error}").into());
    }
    if as_json {
        write_json(&json!({"sent": true, "id": submission_id}))?;
    } else {
        println!("Thanks, your feedback was sent.");
    }
    Ok(0)
}

fn survey_properties(text: &str, submission_id: &str) -> Map<String, Value> {
    let response = redact(text);
    let mut properties = Map::new();
    properties.insert("$survey_id".into(), json!(FEEDBACK_SURVEY_ID));
    properties.insert(
        format!("$survey_response_{FEEDBACK_QUESTION_ID}"),
        json!(response),
    );
    properties.insert("$survey_response".into(), json!(response));
    properties.insert(
        "$survey_questions".into(),
        json!([{
            "id": FEEDBACK_QUESTION_ID,
            "question": FEEDBACK_QUESTION,
            "response": response,
        }]),
    );
    properties.insert("$survey_submission_id".into(), json!(submission_id));
    properties.insert("$survey_completed".into(), json!(true));
    properties
}

fn survey_id() -> Result<String> {
    Ok(environment()?
        .si_feedback_survey_id
        .clone()
        .unwrap_or_else(|| FEEDBACK_SURVEY_ID.into()))
}

/// Replaces every credential that the patterns name with `[redacted]`.
pub(super) fn redact(text: &str) -> String {
    let mut output = String::with_capacity(text.len());
    let mut index = 0;
    while index < text.len() {
        if let Some(end) = secret_at(text, index) {
            output.push_str("[redacted]");
            index = end;
        } else if let Some(character) = text.get(index..).and_then(|rest| rest.chars().next()) {
            output.push(character);
            index += character.len_utf8();
        }
    }
    output
}

fn secret_at(text: &str, index: usize) -> Option<usize> {
    let rest = text.get(index..)?;
    if let Some(end) = private_key_block(rest) {
        return Some(index + end);
    }
    [
        token(rest, "Bearer ", is_not_space, 1),
        jwt(rest),
        token(rest, "si_", is_key, 8),
        token(rest, "phc_", is_not_space, 1),
        token(rest, "ghp_", is_alphanumeric, 20),
        token(rest, "gho_", is_alphanumeric, 20),
        token(rest, "ghu_", is_alphanumeric, 20),
        token(rest, "ghs_", is_alphanumeric, 20),
        token(rest, "ghr_", is_alphanumeric, 20),
        token(rest, "sk-", is_key, 20),
        token(rest, "AKIA", is_upper_or_digit, 16),
    ]
    .into_iter()
    .flatten()
    .next()
    .map(|end| index + end)
}

/// The end of a PEM private key block, from its BEGIN line through its END line.
fn private_key_block(rest: &str) -> Option<usize> {
    let header = rest.lines().next()?;
    let begins = header.starts_with("-----BEGIN ");
    let ends = header.ends_with("PRIVATE KEY-----");
    if !begins || !ends {
        return None;
    }
    let start = rest.find("\n-----END ")? + 1;
    let end = rest
        .get(start..)?
        .find('\n')
        .map_or(rest.len(), |offset| start + offset);
    Some(end)
}

fn token(rest: &str, prefix: &str, allowed: fn(u8) -> bool, minimum: usize) -> Option<usize> {
    let tail = rest.strip_prefix(prefix)?;
    let length = length(tail, allowed);
    (length >= minimum).then_some(prefix.len() + length)
}

fn jwt(rest: &str) -> Option<usize> {
    let tail = rest.strip_prefix("eyJ")?;
    let first = length(tail, is_key);
    let tail = tail.get(first..)?.strip_prefix('.')?;
    let second = length(tail, is_key);
    let tail = tail.get(second..)?.strip_prefix('.')?;
    let third = length(tail, is_key);
    (first > 0 && second > 0 && third > 0).then_some(3 + first + 1 + second + 1 + third)
}

fn length(text: &str, allowed: fn(u8) -> bool) -> usize {
    text.bytes().take_while(|byte| allowed(*byte)).count()
}

fn is_key(byte: u8) -> bool {
    byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'-')
}

fn is_alphanumeric(byte: u8) -> bool {
    byte.is_ascii_alphanumeric()
}

fn is_upper_or_digit(byte: u8) -> bool {
    byte.is_ascii_digit() || byte.is_ascii_uppercase()
}

fn is_not_space(byte: u8) -> bool {
    !byte.is_ascii_whitespace()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn survey_properties_carry_the_question_and_submission() {
        let properties = survey_properties("si_abcdefgh leaked", "submission-1");
        assert_eq!(
            Value::Object(properties),
            json!({
                "$survey_id": "01a27516-e0fd-0000-e7f2-6720cbc09cb9",
                "$survey_response_7f696537-cddf-4017-8b81-2d40a5e85ae4": "[redacted] leaked",
                "$survey_response": "[redacted] leaked",
                "$survey_questions": [{
                    "id": "7f696537-cddf-4017-8b81-2d40a5e85ae4",
                    "question": "Got feedback? Tell us what's on your mind – bugs, ideas, or anything else.",
                    "response": "[redacted] leaked",
                }],
                "$survey_submission_id": "submission-1",
                "$survey_completed": true,
            })
        );
    }

    #[test]
    fn each_credential_is_redacted() {
        for secret in [
            "si_abcdefgh",
            "Bearer abc.def",
            "eyJhbGciOi.payload.signature",
            "phc_abc123",
            "ghp_abcdefghijklmnopqrst",
            "gho_abcdefghijklmnopqrst",
            "ghu_abcdefghijklmnopqrst",
            "ghs_abcdefghijklmnopqrst",
            "ghr_abcdefghijklmnopqrst",
            "sk-abcdefghijklmnopqrst",
            "AKIA1234567890ABCDEF",
        ] {
            assert_eq!(
                redact(&format!("before {secret} after")),
                "before [redacted] after",
                "{secret}"
            );
        }
        let begin = "-----BEGIN ";
        let end = "-----END ";
        let kind = "RSA PRIVATE KEY-----";
        let key = format!("{begin}{kind}\nMIIEabc\n{end}{kind}");
        assert_eq!(redact(&format!("x\n{key}\ny")), "x\n[redacted]\ny");
    }

    #[test]
    fn ordinary_text_is_untouched() {
        for text in [
            "si svm ls is slow on a large project",
            "the token starts with si_ but has no body",
            "sk- is a prefix, not a key",
            "AKIA is an AWS prefix",
            "eyJ is only the start of a JWT",
            "ghp_abc is too short",
            "phc_",
            "Bearer",
        ] {
            assert_eq!(redact(text), text);
        }
    }

    #[test]
    fn adjacent_and_utf8_text_keeps_its_shape() {
        assert_eq!(
            redact("héllo si_abcdefgh — done"),
            "héllo [redacted] — done"
        );
    }
}
