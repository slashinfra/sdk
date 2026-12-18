//! The docs site that every error links: one origin, one errors page per code and one page per top-level command.

/// The origin of every docs link the CLI prints.
pub(super) const ORIGIN: &str = "https://slashinfra.com";

/// The reference page of an error code: the anchor of its row on the errors page.
pub(super) fn error_page(code: &str) -> String {
    format!("{ORIGIN}/docs/reference/errors.md#{code}")
}

/// The reference page of a top-level command, or the CLI reference when the words name no command.
pub(super) fn cli_page(command: Option<&str>) -> String {
    match command {
        Some(command) => format!("{ORIGIN}/docs/cli/{command}.md"),
        None => format!("{ORIGIN}/docs/reference/cli.md"),
    }
}
