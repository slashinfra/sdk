use crate::guest::HOST_ZONE;
use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum SshCommand {
    #[command(about = format!("Let ssh, scp, rsync and editors reach every SVM as <name>.{HOST_ZONE}."))]
    Setup {
        #[arg(long)]
        remove: bool,
    },
}
