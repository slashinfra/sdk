use crate::client;
use clap::{Args, Subcommand};
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Inbox {
    /// List the new messages of an SVM's inbox, oldest first
    #[command(after_help = "Examples:\n  si svm inbox ls\n  si svm inbox ls web --all")]
    Ls {
        /// The SVM whose messages to list; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Also list acknowledged messages.
        #[arg(long)]
        all: bool,
        /// The most messages to list, 1 to 200; 50 by default.
        #[arg(long, default_value_t = 50, value_parser = clap::value_parser!(u16).range(1..=200))]
        limit: u16,
    },
    /// Print one message: sender, subject, text and attachments
    #[command(
        after_help = "Examples:\n  si svm inbox read 01JCK3DDDDDDDDDDDDDDDDDDDD\n  si svm inbox read web 01JCK3DDDDDDDDDDDDDDDDDDDD"
    )]
    Read {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The message id.
        #[arg(value_name = "ID")]
        id: Option<String>,
    },
    /// Save one message and its attachments to a directory
    #[command(
        after_help = "Examples:\n  si svm inbox get 01JCK3DDDDDDDDDDDDDDDDDDDD\n  si svm inbox get 01JCK3DDDDDDDDDDDDDDDDDDDD --dir ./mail"
    )]
    Get {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The message id.
        #[arg(value_name = "ID")]
        id: Option<String>,
        /// The directory to save into; ./<id>/ by default.
        #[arg(long, value_name = "DIR")]
        dir: Option<String>,
    },
    /// Mark messages as handled so inbox ls no longer lists them
    #[command(
        after_help = "Examples:\n  si svm inbox ack 01JCK3DDDDDDDDDDDDDDDDDDDD\n  si svm inbox ack 01JCK3DDDDDDDDDDDDDDDDDDDD 01JCK3EEEEEEEEEEEEEEEEEEEE"
    )]
    Ack {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The message ids.
        #[arg(value_name = "ID")]
        ids: Vec<String>,
    },
    /// Reply to a Telegram message in the chat that sent it
    #[command(
        after_help = "Examples:\n  si svm inbox reply 01JCK3DDDDDDDDDDDDDDDDDDDD --text 'On it.'\n  si svm inbox reply web 01JCK3DDDDDDDDDDDDDDDDDDDD --file reply.txt"
    )]
    Reply {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The message id.
        #[arg(value_name = "ID")]
        id: Option<String>,
        #[command(flatten)]
        input: MessageInput,
    },
    /// Send a message to the inbox of an SVM
    #[command(
        after_help = "Examples:\n  si svm inbox send worker-1 --text hi\n  si svm inbox send worker-1 --file report.txt --subject 'Build report'"
    )]
    Send {
        /// The SVM whose inbox receives the message.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: String,
        #[command(flatten)]
        input: MessageInput,
        /// The subject of the message.
        #[arg(long, value_name = "SUBJECT")]
        subject: Option<String>,
    },
    /// Turn email on for an SVM
    Enable {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Turn email off; mail to the SVM is refused
    Disable {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Set who may email the SVM: anyone, no one, or listed addresses
    Senders {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Refuse every sender.
        #[arg(long, conflicts_with = "allow")]
        none: bool,
        /// An exact sender address that may mail the SVM; repeat it.
        #[arg(long = "allow", value_name = "ADDRESS")]
        allow: Vec<String>,
    },
    /// Set whether a new message wakes a sleeping SVM
    #[command(allow_missing_positional = true)]
    Wake {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// on wakes the SVM on a new message; off lets it wait in the mailbox.
        #[arg(value_name = "STATE", value_parser = ["on", "off"], add = ArgValueCandidates::new(|| client::fixed_candidates(&["on", "off"])))]
        state: String,
    },
    /// Set or remove the webhook that receives each message.
    Webhook {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The HTTPS URL that receives each message as a POST.
        #[arg(conflicts_with = "remove")]
        url: Option<String>,
        /// Remove the webhook instead of setting one.
        #[arg(long)]
        remove: bool,
        /// Replace the webhook secret and print the new one once
        #[arg(long, conflicts_with_all = ["url", "remove"])]
        rotate: bool,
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

#[derive(Args)]
pub(crate) struct MessageInput {
    /// The text of the message.
    #[arg(
        long,
        value_name = "TEXT",
        conflicts_with = "file",
        required_unless_present = "file"
    )]
    pub(crate) text: Option<String>,
    /// A file that holds the text; - reads standard input.
    #[arg(
        long,
        value_name = "FILE",
        conflicts_with = "text",
        required_unless_present = "text"
    )]
    pub(crate) file: Option<String>,
}
