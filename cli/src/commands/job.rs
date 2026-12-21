use crate::{client, guest::HOME};
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(clap::Args)]
pub(crate) struct JobExecution {
    /// The SVM to use; defaults to the one set with si svm default.
    #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
    pub(crate) svm: Option<String>,
    /// Run this shell script with bash -c instead of a program.
    #[arg(short = 'c', long)]
    pub(crate) command: Option<String>,
    #[arg(
        long,
        help = format!("The working directory in the SVM; relative paths start at {HOME}.")
    )]
    pub(crate) cwd: Option<String>,
    /// A variable of this job only; repeat it. The value is split at its first `=`.
    #[arg(long, value_name = "KEY=value")]
    pub(crate) env: Vec<String>,
    /// Run as this user; the image's user or the default user otherwise.
    #[arg(long, value_name = "USER")]
    pub(crate) user: Option<String>,
    /// The program and its arguments, after --.
    #[arg(last = true)]
    pub(crate) program: Vec<String>,
}

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Job {
    /// Start a command in the background in an SVM and print its job id
    Start(JobExecution),
    /// List the jobs of an SVM
    Ls {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Print the output of a job
    Logs {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The job number, as listed by si svm job ls.
        number: Option<String>,
        /// Keep printing new lines until the job ends.
        #[arg(short, long)]
        follow: bool,
    },
    /// Wait for a job to end and exit with its exit code
    Wait {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The job number, as listed by si svm job ls.
        number: Option<String>,
        /// Give up after this many seconds and exit 124; the job keeps running.
        #[arg(long)]
        timeout: Option<u64>,
    },
    /// Kill a job.
    Kill {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The job number, as listed by si svm job ls.
        number: Option<String>,
    },
}
