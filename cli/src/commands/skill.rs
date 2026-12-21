use clap::{Args, Subcommand};

#[derive(Args)]
pub(crate) struct SkillOptions {
    /// For the user's home directory
    #[arg(long, conflicts_with = "project_scope")]
    pub(crate) user: bool,
    /// For the current git repository
    #[arg(long = "project", id = "project_scope")]
    pub(crate) project_scope: bool,
    /// A skill to process: si or si-sdk; repeat it. Both by default
    #[arg(long, value_name = "SKILL", value_parser = ["si", "si-sdk"])]
    pub(crate) skill: Vec<String>,
    /// Skip the prompts; --user or --project is still required without a terminal.
    #[arg(long)]
    pub(crate) yes: bool,
}

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
#[allow(clippy::doc_markdown)]
pub(crate) enum SkillCommand {
    /// Install the si and SDK skills for Claude Code, Codex and OpenCode
    Install(SkillOptions),
    /// Remove the skills that si skill install wrote
    Uninstall(SkillOptions),
}
