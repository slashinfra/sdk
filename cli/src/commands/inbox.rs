use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Inbox {
    /// Turn the inbox on; the senders of its rule may then mail the SVM.
    Enable {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Turn the inbox off; mail to it is rejected at SMTP.
    Disable {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Set the senders that may mail the SVM: any by default, or the exact addresses that are allowed.
    Senders {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Refuse every sender.
        #[arg(long, conflicts_with = "allow")]
        none: bool,
        /// An exact sender address that may mail the SVM; repeat it.
        #[arg(long = "allow", value_name = "ADDRESS")]
        allow: Vec<String>,
    },
    /// Wake the SVM when a new message arrives, or let the message wait in the mailbox.
    #[command(allow_missing_positional = true)]
    Wake {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// on wakes the SVM on a new message; off lets it wait in the mailbox.
        #[arg(value_name = "STATE", value_parser = ["on", "off"], add = ArgValueCandidates::new(|| client::fixed_candidates(&["on", "off"])))]
        state: String,
    },
    /// Set or remove the webhook that receives each message.
    Webhook {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The HTTPS URL that receives each message as a POST.
        #[arg(conflicts_with = "remove")]
        url: Option<String>,
        /// Remove the webhook instead of setting one.
        #[arg(long)]
        remove: bool,
    },
    /// Connect a Telegram bot to the inbox, pair a user or set the allowed users.
    #[command(subcommand_precedence_over_arg = true)]
    Telegram {
        /// The SVM whose bot to manage; omit it for the default SVM.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: Telegram,
    },
}

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Telegram {
    /// Connect a bot; the token comes from a file or standard input, never from a command-line argument.
    Connect {
        /// The file that holds the bot token; without it the token is read from standard input.
        #[arg(long, value_name = "FILE")]
        token_file: Option<String>,
    },
    /// Remove the bot, its webhook and its token.
    Disconnect,
    /// Make a new pairing code: the user sends `/start <code>` to the bot.
    Pair,
    /// Replace the numeric Telegram user ids that may send to the inbox.
    Users {
        /// A numeric Telegram user id; repeat it. Omit all ids to clear the list.
        #[arg(value_name = "ID")]
        ids: Vec<String>,
    },
}
