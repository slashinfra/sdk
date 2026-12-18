use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Schedule {
    /// Add a schedule that runs a command or puts a message into the inbox.
    #[command(
        after_help = "Examples:\n  si svm schedule add build-1 --name nightly --cron '0 3 * * *' --tz Europe/Berlin -- make backup\n  si svm schedule add --name digest --cron '0 9 * * 1' --inbox-subject Digest --inbox-text 'The week starts'"
    )]
    Add {
        /// The SVM to schedule; omit it for the default SVM.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The name of the schedule: lowercase letters, digits and -, unique per SVM.
        #[arg(long)]
        name: String,
        /// A five-field cron; its two next fires must be at least the plan minimum apart.
        #[arg(long)]
        cron: String,
        /// An IANA timezone; UTC by default.
        #[arg(long)]
        tz: Option<String>,
        /// The time limit of the command, in seconds.
        #[arg(long)]
        timeout: Option<u64>,
        /// The subject of an inbox message; use with --inbox-text instead of a command.
        #[arg(long = "inbox-subject", value_name = "SUBJECT")]
        inbox_subject: Option<String>,
        /// The text of an inbox message.
        #[arg(long = "inbox-text", value_name = "TEXT")]
        inbox_text: Option<String>,
        /// `skip` refuses a fire while the previous run still runs; `allow` starts both.
        #[arg(long, value_parser = ["skip", "allow"], default_value = "skip")]
        concurrency: String,
        /// The command to run, after --.
        #[arg(last = true, value_name = "COMMAND")]
        command: Vec<String>,
    },
    /// List the schedules of an SVM with their next fire.
    Ls {
        /// The SVM whose schedules to list; omit it for the default SVM.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Print one schedule of an SVM.
    Get {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "ID")]
        schedule: Option<String>,
    },
    /// Delete a schedule and its run history.
    Rm {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "SCHEDULE")]
        schedule: Option<String>,
    },
    /// Run a schedule now without moving its next fire.
    Run {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "SCHEDULE")]
        schedule: Option<String>,
    },
    /// List the last runs of a schedule, newest first.
    Runs {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "SCHEDULE")]
        schedule: Option<String>,
    },
    /// Turn the minute tick on for a schedule.
    Enable {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "SCHEDULE")]
        schedule: Option<String>,
    },
    /// Turn the minute tick off for a schedule; its next fire stays stored.
    Disable {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The schedule id, from si svm schedule ls.
        #[arg(value_name = "SCHEDULE")]
        schedule: Option<String>,
    },
}
