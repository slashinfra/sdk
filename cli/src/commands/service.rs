use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Service {
    /// Add a service and start it; the command starts after --.
    #[command(
        after_help = "Examples:\n  si svm service add web --port 3000 -- npm start\n  si svm service add api --needs db --env DEBUG=1 -- python3 server.py"
    )]
    Add {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The name of the service: letters, digits, - and _.
        name: Option<String>,
        /// The TCP port the service listens on; a preview waits while it is starting.
        #[arg(long, value_parser = clap::value_parser!(u16).range(1..))]
        port: Option<u16>,
        /// Start after these services are running, as A,B.
        #[arg(long)]
        needs: Option<String>,
        /// The working directory of the program; the user's home by default.
        #[arg(long)]
        dir: Option<String>,
        /// A variable of the service, as KEY=VALUE; repeat it.
        #[arg(long = "env", value_name = "KEY=VALUE")]
        env: Vec<String>,
        /// The program and its arguments, after --.
        #[arg(last = true, required = true, value_name = "PROGRAM")]
        program: Vec<String>,
    },
    /// List the services: name, state, pid, restarts and port.
    Ls {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Print one service: its definition and state.
    Get {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
    },
    /// Start a service now and after every wake.
    Start {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
    },
    /// Stop a service; it stays stopped across a sleep.
    Stop {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
    },
    /// Stop a service and start it again.
    Restart {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
    },
    /// Delete a service and stop it.
    Rm {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
    },
    /// Print the log of a service.
    Logs {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The service name.
        name: Option<String>,
        /// Follow the log as it grows.
        #[arg(short, long)]
        follow: bool,
    },
}
