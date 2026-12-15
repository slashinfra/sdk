use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum TerminalCommand {
    /// List the terminals of an SVM.
    Ls,
    /// Start a terminal that stays after a disconnect; a login shell by default.
    New {
        /// The terminal name: 1-32 of a-z, 0-9, - and _.
        #[arg(long)]
        name: Option<String>,
        /// The command to run, after --.
        #[arg(last = true, value_name = "COMMAND")]
        command: Vec<String>,
    },
    /// Print the screen and history of a terminal.
    Read {
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: String,
        /// The number of history lines to print.
        #[arg(long, value_name = "N")]
        lines: Option<u64>,
    },
    /// Paste text into a terminal and press enter.
    Send {
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: String,
        /// The text to paste.
        #[arg(value_name = "TEXT", allow_hyphen_values = true)]
        text: String,
    },
    /// Press keys in a terminal.
    Keys {
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: String,
        /// The keys to press, such as ctrl+c or enter.
        #[arg(value_name = "KEY", required = true)]
        keys: Vec<String>,
    },
    /// End the program of a terminal.
    Kill {
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: String,
    },
    /// Remove an ended terminal.
    Rm {
        /// The terminal name.
        #[arg(value_name = "NAME")]
        name: String,
    },
}
