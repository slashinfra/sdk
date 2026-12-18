use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum SetupCommand {
    /// Let ssh, scp, rsync and editors on this computer reach every SVM by name
    Ssh {
        /// Remove the block that si setup ssh added
        #[arg(long)]
        remove: bool,
    },
}
