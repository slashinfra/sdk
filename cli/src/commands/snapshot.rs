use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Snapshot {
    /// Take a snapshot of an SVM's disk.
    Create {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The snapshot name; by default the SVM name or id and a timestamp.
        #[arg(long)]
        name: Option<String>,
    },
    /// List the snapshots of the project, newest first.
    Ls,
    /// Rename a snapshot.
    Rename {
        /// The snapshot id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: String,
        /// The new name of the snapshot.
        name: String,
    },
    /// Delete a snapshot that no SVM uses.
    Rm {
        /// The snapshot id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: String,
    },
}
