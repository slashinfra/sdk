use crate::{client, guest::HOME};
use clap_complete::engine::ArgValueCandidates;

#[derive(clap::Args)]
pub(crate) struct Execution {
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
    /// Give up after this many seconds, from 1 to 30; the command exits 124.
    #[arg(long)]
    pub(crate) timeout: Option<u64>,
    /// A variable of this command only; repeat it. The value is split at its first `=`.
    #[arg(long, value_name = "KEY=value")]
    pub(crate) env: Vec<String>,
    /// Run as this user; the image's user or the default user otherwise.
    #[arg(long, value_name = "USER")]
    pub(crate) user: Option<String>,
    /// The program and its arguments, after --.
    #[arg(last = true)]
    pub(crate) program: Vec<String>,
}
