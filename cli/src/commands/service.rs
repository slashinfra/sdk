use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Service {
    /// Add a service and start it; the command starts after --.
    #[command(
        after_help = "Examples:\n  si svm svc add web --port 3000 -- npm start\n  si svm svc add api --needs db --env DEBUG=1 -- python3 server.py"
    )]
    Add {
        /// The name of the service: letters, digits, - and _.
        name: String,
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
    Ls,
    /// Start a service now and after every wake.
    Start {
        /// The service name.
        name: String,
    },
    /// Stop a service; it stays stopped across a sleep.
    Stop {
        /// The service name.
        name: String,
    },
    /// Stop a service and start it again.
    Restart {
        /// The service name.
        name: String,
    },
    /// Delete a service and stop it.
    Rm {
        /// The service name.
        name: String,
    },
    /// Print the log of a service.
    Logs {
        /// The service name.
        name: String,
        /// Follow the log as it grows.
        #[arg(short, long)]
        follow: bool,
    },
}
