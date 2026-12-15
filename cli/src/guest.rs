//! The guest platform names that the CLI prints in paths and hints, and the calls of the guest programs that serve them.

use crate::{
    Result,
    client::{Connection, exit_code, query},
};
use reqwest::Method;

/// The home directory of the account that runs an SVM's programs.
pub(super) const HOME: &str = "/home/user";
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
