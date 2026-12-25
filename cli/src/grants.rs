use crate::{Result, client::Connection, commands::GrantCommand, json::write_json};
use serde_json::json;

const MAX_GRANT_TTL_S: u64 = 900;

/// Runs one `si svm grant` command and returns the process exit code.
pub(super) fn run(command: &GrantCommand, json_output: bool, project: Option<&str>) -> Result<u8> {
    match command {
        GrantCommand::Create {
            svm,
            method,
            path,
            args,
            ttl,
        } => {
            let ttl_s = ttl.as_deref().map(crate::ports::ttl_seconds).transpose()?;
            if ttl_s.is_some_and(|seconds| seconds > MAX_GRANT_TTL_S) {
                return Err(crate::failure(
                    "a grant lives at most 15 minutes; use --ttl 15m or less",
                    2,
                    None,
                ));
            }
            let connection = Connection::svm(svm.as_deref(), project)?;
            let resource = connection
                .request_resource()
                .ok_or("the API did not name the host of the SVM; run si svm ls")?;
            let detail = if args.is_empty() {
                json!({
                    "type": "si_svm",
                    "locations": [resource],
                    "actions": method,
                    "paths": path,
                })
            } else {
                json!({
                    "type": "si_svm",
                    "locations": [resource],
                    "actions": method,
                    "paths": path,
                    "args": args,
                })
            };
            let authorization_details = serde_json::to_string(&vec![detail])?;
            let narrowing = crate::oauth::Narrowing {
                authorization_details: &authorization_details,
                ttl_s,
            };
            let tokens = crate::oauth::grant_token(&connection.client, &resource, &narrowing)?;
            let expires_at = crate::oauth::now_seconds()
                .saturating_add(i64::try_from(tokens.expires_in).unwrap_or(i64::MAX))
                .saturating_mul(1000);
            let url = format!("{resource}/?si_access={}", tokens.access_token);
            if json_output {
                write_json(&json!({
                    "url": url,
                    "token": tokens.access_token,
                    "expires_at": expires_at,
                }))?;
            } else {
                println!("{url}");
            }
            Ok(0)
        }
        GrantCommand::Revoke { link } => {
            let parsed = url::Url::parse(link)
                .map_err(|_| "give a grant link with si_access; run si svm grant --help")?;
            let token = parsed
                .query_pairs()
                .find(|(name, _)| name == "si_access")
                .map(|(_, value)| value.into_owned())
                .filter(|value| !value.is_empty())
                .ok_or("the link has no si_access token; run si svm grant --help")?;
            let connection = Connection::api(project)?;
            crate::oauth::revoke_grant(&connection.client, &token)?;
            if json_output {
                write_json(&json!({"revoked": true}))?;
            } else {
                println!("revoked");
            }
            Ok(0)
        }
    }
}
