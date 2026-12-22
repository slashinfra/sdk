//! The guest platform names that the CLI prints in paths and hints, and the calls of the guest programs that serve them.

use crate::{
    Result,
    client::{Connection, exit_code, query},
};
use reqwest::Method;

/// The home directory of the account that runs an SVM's programs.
pub(super) const HOME: &str = "/home/user";
/// The SSH user of the guest account in every SVM.
pub(super) const SSH_USER: &str = "user";
/// The DNS zone of every SVM host name.
pub(super) const HOST_ZONE: &str = "slashinfra.dev";
/// Resolves an SVM path as `si svm cp` and `--cwd` do: an absolute path stays; `""`, `.` and `~` are the home directory; anything else starts at the home directory.
pub(super) fn resolve_path(path: &str, home_trailing_slash: bool) -> String {
    if path.starts_with('/') {
        path.to_owned()
    } else if ["", ".", "~"].contains(&path) {
        if home_trailing_slash {
            format!("{HOME}/")
        } else {
            HOME.to_owned()
        }
    } else {
        format!("{HOME}/{}", path.strip_prefix("~/").unwrap_or(path))
    }
}
/// Maps the guest's missing working directory refusal to `cwd_not_found` with a message that names the folder and the guest home. The
/// node answers `cwd_not_found`; an older node answers `not_found`.
pub(super) fn cwd_error(
    error: Box<dyn std::error::Error>,
    cwd: Option<&str>,
) -> Box<dyn std::error::Error> {
    if let Some(cwd) = cwd
        && error
            .downcast_ref::<crate::auth::ApiError>()
            .and_then(crate::auth::ApiError::code)
            .is_some_and(|code| matches!(code, "cwd_not_found" | "not_found"))
    {
        let message = format!("no directory {cwd} in the SVM; its home is {HOME}");
        return crate::auth::error_of(
            &serde_json::json!({
                "error": message,
                "code": "cwd_not_found",
                "fix": "Create the folder or change `cwd`.",
            })
            .to_string(),
            "",
        );
    }
    error
}
/// The persistent terminal program: `new`, `ls`, `read`, `send`, `keys`, `kill`, `rm` and `attach`.
pub(super) const TERMINAL_PATH: &str = "/usr/local/bin/terminal";
/// The coding-agent program: `run`, `send`, `sessions` and `follow`.
pub(super) const AGENT_PATH: &str = "/usr/local/bin/agent";
/// The SVM identity program: prints a workload identity token for `--audience <aud>`.
pub(super) const SVM_IDENTITY_PATH: &str = "/usr/lib/slashinfra/bin/si-identity";

/// Runs a platform program of the SVM with an argv, and returns its exit code and the output of its standard output and standard error.
///
/// The plain command answer merges the two streams, so a refusal of the program reaches the user in the order it wrote it.
pub(super) fn run(connection: &Connection, path: &str, words: &[String]) -> Result<(u8, String)> {
    let response = connection.checked(
        Method::POST,
        &format!("{path}?{}", query(words, None, None, &[])),
        vec![],
    )?;
    let code = exit_code(&response, true)?;
    Ok((code, response.text()?))
}
