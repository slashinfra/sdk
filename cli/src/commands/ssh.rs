use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum SshCommand {
    /// Let ssh, scp, rsync and editors on this computer reach every SVM by name
    Setup {
        /// Remove the block that si ssh setup added
        #[arg(long)]
        remove: bool,
    },
}
