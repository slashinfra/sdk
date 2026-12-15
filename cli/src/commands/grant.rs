use crate::{client, guest::HOME};
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum GrantCommand {
    /// Mint a grant that admits these methods and paths; print its link.
    #[command(
        after_help = format!("Examples:\n  si svm grant create build-1 --method GET --path '{HOME}/out/**'\n  si svm grant create --method GET --method HEAD --path '{HOME}/site/**' --ttl 15m\n  si svm grant create build-1 --method POST --path /bin/bash --arg -c --arg 'make test'")
    )]
    Create {
        /// The SVM that the grant reaches; omit it for the default SVM.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// An HTTP method that the grant admits; repeat it.
        #[arg(long, required = true, value_parser = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])]
        method: Vec<String>,
        /// A path glob in the SVM: `*` stays in one segment, `**` crosses them; repeat it.
        #[arg(long, required = true, value_name = "GLOB")]
        path: Vec<String>,
        /// An exact `arg` value that a run must carry, in order; repeat it.
        #[arg(long = "arg", value_name = "VALUE", allow_hyphen_values = true)]
        args: Vec<String>,
        /// The life of the grant, as 15m, 900s or seconds; at most 15 minutes (900 seconds).
        #[arg(long, value_name = "DURATION")]
        ttl: Option<String>,
    },
    /// Revoke one SVM API grant by its link.
    Revoke {
        /// The grant link (`https://<host>/?si_access=<token>`).
        #[arg(value_name = "LINK")]
        link: String,
    },
}
