use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Port {
    /// List the open ports of an SVM with their addresses
    Ls {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Publish a port of an SVM at an HTTPS address, for members or with --public for anyone
    Open {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The port number, from 1 to 65535.
        #[arg(value_parser = clap::value_parser!(u16).range(1..=65535))]
        port: Option<u16>,
        /// Let anyone reach the port, not only members and link holders.
        #[arg(long)]
        public: bool,
        /// Keep the port for members and link holders; the default.
        #[arg(long)]
        auth: bool,
    },
    /// Close a port and invalidate its links.
    Close {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The port number, from 1 to 65535.
        #[arg(value_parser = clap::value_parser!(u16).range(1..=65535))]
        port: Option<u16>,
    },
    /// Print a link to an open port
    Url {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The port number, from 1 to 65535.
        #[arg(value_parser = clap::value_parser!(u16).range(1..=65535))]
        port: Option<u16>,
        /// How long the link works: 30m, 1h, 7d or seconds; 1h by default, and 15m for the desktop (port 6080).
        #[arg(long)]
        ttl: Option<String>,
    },
    /// Invalidate every link of a port.
    Rotate {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The port number, from 1 to 65535.
        #[arg(value_parser = clap::value_parser!(u16).range(1..=65535))]
        port: Option<u16>,
    },
    /// Forward a port of an SVM to this computer.
    #[command(
        after_help = "Examples:\n  si svm port forward web 3000\n  si svm port forward web 3000 8000 5432:15432\n  si svm port forward --stdio %h 22"
    )]
    Forward {
        /// Carry one port between standard input and output, as an SSH ProxyCommand does.
        #[allow(clippy::doc_markdown)] // the OpenSSH keyword is help text, not an identifier: the command surface keeps it verbatim
        #[arg(long)]
        stdio: bool,
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// An SVM port, and optionally the local port after a colon.
        #[arg(value_name = "PORT[:LOCAL]")]
        ports: Vec<String>,
    },
}
