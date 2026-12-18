use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum TerminalCommand {
    /// List the terminals of an SVM.
    Ls {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Start a terminal that stays after a disconnect; a login shell by default.
    New {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name: 1-32 of a-z, 0-9, - and _.
        #[arg(long)]
        name: Option<String>,
        /// The command to run, after --.
        #[arg(last = true, value_name = "COMMAND")]
        command: Vec<String>,
    },
    /// Print the screen and history of a terminal.
    Read {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: Option<String>,
        /// The number of history lines to print.
        #[arg(long, value_name = "N")]
        lines: Option<u64>,
    },
    /// Paste text into a terminal and press enter.
    Send {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: Option<String>,
        /// The text to paste.
        #[arg(value_name = "TEXT", allow_hyphen_values = true)]
        text: Option<String>,
    },
    /// Press keys in a terminal.
    Keys {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: Option<String>,
        /// The keys to press, such as ctrl+c or enter.
        #[arg(value_name = "KEY")]
        keys: Vec<String>,
    },
    /// End the program of a terminal.
    Kill {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: Option<String>,
    },
    /// Remove an ended terminal.
    Rm {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: Option<String>,
    },
}
