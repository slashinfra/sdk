use crate::{client, guest::HOME};
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Agent {
    #[command(
        about = "Run a coding agent in an SVM and stream its output",
        long_about = "The agent runs with full access inside the SVM: it edits files and runs commands without asking."
    )]
    Run {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The coding agent: claude, codex or opencode.
        #[arg(long, value_parser = ["claude", "codex", "opencode"])]
        agent: String,
        #[arg(
            long,
            help = format!("The working directory in the SVM; relative paths start at {HOME}.")
        )]
        cwd: Option<String>,
        /// The prompt, after --; a lone - reads it from standard input.
        #[arg(last = true)]
        prompt: Vec<String>,
    },
    /// List the coding agent sessions of an SVM, newest first
    Sessions {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Only the sessions of this agent: claude, codex or opencode.
        #[arg(long, value_parser = ["claude", "codex", "opencode"])]
        agent: Option<String>,
    },
    /// Send a message to a coding agent session
    Send {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The agent session id or terminal name, as listed by si svm agent sessions.
        session: Option<String>,
        /// The message, after --; a lone - reads it from standard input.
        #[arg(last = true)]
        message: Vec<String>,
    },
    /// Attach to the terminal of a coding agent session
    Attach {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The agent session id or terminal name, as listed by si svm agent sessions.
        session: Option<String>,
    },
}
