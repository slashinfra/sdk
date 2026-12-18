use super::{
    grant::GrantCommand, inbox::Inbox, schedule::Schedule, service::Service,
    terminal::TerminalCommand,
};
use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum SvmCommand {
    /// Wake an SVM.
    Start {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Stop an SVM; retain its disk.
    #[command(
        after_help = "A request to the SVM's address or an open port wakes it again, so check a stopped SVM through si ls, not by curl."
    )]
    Stop {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Pause an SVM; retain its processes.
    Pause {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Wait until an SVM reports a state for its generation.
    Wait {
        /// The SVM whose observed state to wait for; omit it for the default SVM.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The observed state to wait for.
        #[arg(long, value_parser = ["running", "paused", "stopped"])]
        state: String,
        /// The generation whose state to observe: the `generation` of the last answer.
        #[arg(long, value_parser = clap::value_parser!(u64).range(1..))]
        generation: u64,
        /// The deadline in seconds, 1 to 60; 30 by default.
        #[arg(long, value_parser = clap::value_parser!(u64).range(1..=60))]
        timeout: Option<u64>,
    },
    /// Print the sleep policy of an SVM; set it to auto, off or a timer duration.
    #[command(
        after_help = "Examples:\n  si svm sleep build-1\n  si svm sleep build-1 auto\n  si svm sleep build-1 off\n  si svm sleep build-1 30m"
    )]
    Sleep {
        /// The SVM whose sleep policy to show or change.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: String,
        /// The sleep mode: auto, off or a timer such as 30m.
        #[arg(value_name = "MODE", add = ArgValueCandidates::new(|| client::fixed_candidates(&["auto", "off"])))]
        mode: Option<String>,
    },
    /// Print the GitHub connection of an SVM; attach one by id or account, or remove it with off.
    #[command(
        after_help = "Examples:\n  si svm github build-1\n  si svm github build-1 octo-org\n  si svm github build-1 off"
    )]
    Github {
        /// The SVM whose GitHub connection to show or change.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: String,
        /// A connection id or GitHub account to attach, or off to remove it.
        #[arg(value_name = "CONNECTION", add = ArgValueCandidates::new(|| [client::fixed_candidates(&["off"]), client::list_candidates("/connections", "account")].into_iter().flatten().collect()))]
        connection: Option<String>,
    },
    /// Print the address of the remote desktop of an SVM; the first visit starts the desktop.
    #[command(
        after_help = "The page is noVNC on port 6080 of the SVM; members of its organization sign in once in the browser."
    )]
    Desktop {
        /// The SVM to use; defaults to the one set with si use.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Add, list, start, stop and read the services of an SVM.
    #[command(subcommand_precedence_over_arg = true)]
    Service {
        /// The SVM whose services to manage; omit it for the default SVM.
        #[arg(value_name = "SVM", hide = true, add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: Service,
    },
    /// List, start, read, drive and remove the persistent terminals of an SVM.
    #[command(subcommand_precedence_over_arg = true)]
    Terminal {
        /// The SVM whose terminals to manage; omit it for the default SVM.
        #[arg(value_name = "SVM", hide = true, add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: TerminalCommand,
    },
    /// Add, list, run and delete cron schedules of an SVM.
    Schedule {
        #[command(subcommand)]
        command: Schedule,
    },
    /// Show or change the email inbox of an SVM.
    #[command(args_conflicts_with_subcommands = true)]
    Inbox {
        /// The SVM whose inbox to show; omit it when a subcommand follows.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: Option<Inbox>,
    },
    /// Mint a scoped SVM API grant to share, or revoke one by its link.
    Grant {
        #[command(subcommand)]
        command: GrantCommand,
    },
}
