use super::{
    Agent, Execution, GrantCommand, Inbox, Job, Port, Schedule, Service, Snapshot, TerminalCommand,
};
use crate::{client, copy, guest::HOME, resources};
use clap::Subcommand;
use clap_complete::engine::{ArgValueCandidates, ArgValueCompleter};

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
#[allow(
    clippy::large_enum_variant,
    reason = "clap reports each flag as a field of the Create variant"
)]
pub(crate) enum SvmCommand {
    /// Create an SVM and print its name
    #[command(
        group(clap::ArgGroup::new("local_source").args(["dockerfile", "image"]).multiple(true)),
        after_help = "At a terminal it prints the name; piped or with --json it prints the record.\nOther commands take the name (or the id); host is the address, url opens the browser terminal.\n\nExamples:\n  si svm create --name web\n  si svm create --name db --image postgres:17\n  si svm create --name web --dockerfile .\n  si svm create --name web --connect github\n  si svm exec web -- uname -a\n  NAME=$(si svm create --json | jq -r .name)\n  si svm default web            # later commands may omit the SVM"
    )]
    Create {
        /// The SVM's name, unique in its project; its address is the name plus a random ending, such as web-k4m2.slashinfra.dev.
        #[arg(long)]
        name: Option<String>,
        /// The compute mode: shared or dedicated.
        #[arg(long, default_value = "shared", value_parser = ["shared", "dedicated"])]
        compute: String,
        /// The size: 2g, 4g, 8g or 16g; dedicated starts at 4g.
        #[arg(long, value_name = "SIZE", value_parser = resources::size_mib, add = ArgValueCandidates::new(|| client::fixed_candidates(&["2g", "4g", "8g", "16g"])))]
        size: Option<u32>,
        /// The sleep mode: auto, off or a timer such as 30m.
        #[arg(long, value_name = "MODE", add = ArgValueCandidates::new(|| client::fixed_candidates(&["auto", "off"])))]
        sleep: Option<String>,
        /// An SSH key name or id, or all; repeat it.
        #[arg(long = "ssh-key", value_name = "KEY", add = ArgValueCandidates::new(|| [client::fixed_candidates(&["all"]), client::list_candidates("/ssh-keys", "name")].into_iter().flatten().collect()))]
        ssh_keys: Vec<String>,
        /// Create the SVM from an image, such as postgres:17: the local image of that name when this computer has one, else the registry's
        #[arg(long, value_name = "REF", conflicts_with_all = ["dockerfile", "archive", "snapshot", "fork"])]
        image: Option<String>,
        /// Build a Dockerfile with the container engine of this computer and create the SVM from it: a directory with a Dockerfile, or the file
        #[arg(long, value_name = "PATH", conflicts_with_all = ["image", "archive", "snapshot", "fork"])]
        dockerfile: Option<String>,
        /// The build context of --dockerfile; the directory of the Dockerfile by default
        #[arg(long, value_name = "DIR", requires = "dockerfile")]
        context: Option<String>,
        /// The stage of --dockerfile to build
        #[arg(long, value_name = "STAGE", requires = "dockerfile")]
        target: Option<String>,
        /// A build argument of --dockerfile; repeat it
        #[arg(long = "build-arg", value_name = "KEY=VALUE", requires = "dockerfile")]
        build_arg: Vec<String>,
        /// The local container engine: docker, podman, nerdctl, container or buildah; by default the first one that runs
        #[arg(long, value_name = "ENGINE", value_parser = ["docker", "podman", "nerdctl", "container", "buildah"], requires = "local_source")]
        engine: Option<String>,
        /// Create the SVM from a docker save or OCI layout tar; - reads standard input
        #[arg(long, value_name = "TAR", conflicts_with_all = ["image", "dockerfile", "snapshot", "fork"])]
        archive: Option<String>,
        /// The registry connection of --image: an id or host; by default the one for the image's host
        #[arg(long, value_name = "CONNECTION", requires = "image")]
        registry: Option<String>,
        /// Create the SVM from a snapshot; the disk of the snapshot is its starting disk.
        #[arg(long, conflicts_with_all = ["fork", "image", "dockerfile", "archive"], add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: Option<String>,
        /// Take a snapshot of an SVM and create this SVM from it.
        #[arg(long, conflicts_with_all = ["snapshot", "image", "dockerfile", "archive"], add = ArgValueCandidates::new(client::svm_candidates))]
        fork: Option<String>,
        /// Turn on the email inbox of the new SVM. It is off by default.
        #[arg(long)]
        email: bool,
        /// An exact sender address that may mail the new SVM; repeat it. Implies --email.
        #[arg(long = "allow-sender", value_name = "ADDRESS")]
        allow_sender: Vec<String>,
        /// Copy the workload settings of a profile: a profile id or name.
        #[arg(long, conflicts_with = "no_profile", add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: Option<String>,
        /// Do not copy the default profile of the project.
        #[arg(long = "no-profile", conflicts_with = "profile")]
        no_profile: bool,
        /// An environment variable of the new SVM, as KEY=VALUE; repeat it.
        #[arg(long = "env", value_name = "KEY=VALUE")]
        env: Vec<String>,
        /// Turn on the domain filter of the new SVM.
        #[arg(long = "egress-filter")]
        egress_filter: bool,
        /// A destination that the domain filter permits; repeat it. An exact hostname or `*.domain`.
        #[arg(long = "allow-domain", value_name = "DOMAIN")]
        allow_domain: Vec<String>,
        /// Inject a preset's rules with a secret, as PRESET:SECRET; repeat it.
        #[arg(long = "inject", value_name = "PRESET:SECRET")]
        inject: Vec<String>,
        /// Inject a custom header, as DOMAIN:HEADER:SECRET[:PREFIX]; repeat it.
        #[arg(long = "inject-rule", value_name = "DOMAIN:HEADER:SECRET[:PREFIX]")]
        inject_rule: Vec<String>,
        /// Attach a connection by id or name in the project; repeat it.
        #[arg(long = "connect", value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connect: Vec<String>,
        /// Make the new SVM the default for commands that name none.
        #[arg(long = "default")]
        make_default: bool,
        /// Delete the SVM automatically after this duration; the longest is 30 days. For example 72h.
        #[arg(long, value_name = "DURATION")]
        ttl: Option<String>,
        /// Return an existing SVM with the same name instead of failing.
        #[arg(long, requires = "name")]
        get_or_create: bool,
        /// A label of the new SVM, as KEY=VALUE; repeat it.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(long, value_name = "TOOLSETS", conflicts_with_all = ["image", "dockerfile", "archive"], add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// List the SVMs of the project, newest first
    #[command(
        visible_alias = "list",
        after_help = "Examples:\n  si svm ls\n  si svm ls --label app=web --label tier=api"
    )]
    Ls {
        /// Keep the SVMs that carry this label as KEY=VALUE; repeat it, all pairs must match.
        #[arg(long, value_name = "KEY=VALUE")]
        label: Vec<String>,
    },
    /// Print everything about one SVM: address, state, email, ports and permissions (inside an SVM: this SVM)
    #[command(
        after_help = "Examples:\n  si svm get web\n  si svm get            # inside an SVM: this SVM\n  si svm get web --json | jq -r .inbox.address"
    )]
    Get {
        /// The SVM to show; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Show what an SVM used, the hosts it reached and why it woke or slept
    #[command(
        after_help = "Examples:\n  si svm activity web\n  si svm activity web --from 24h --usage\n  si svm activity web --json | jq -r '.[].hosts[].name' | sort | uniq -c"
    )]
    Activity {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// How far back to start, such as 30m or 24h; the oldest is 7 days.
        #[arg(long, value_name = "DURATION")]
        from: Option<String>,
        /// How far back to stop; now by default.
        #[arg(long, value_name = "DURATION")]
        to: Option<String>,
        /// Show vCPU, memory and disk for each minute instead.
        #[arg(long)]
        usage: bool,
    },
    /// Set, print or clear the SVM that si svm commands use when they name none
    Default {
        /// The SVM to make the default; without it, the current default or a picker.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Clear the saved default SVM.
        #[arg(long, conflicts_with = "svm")]
        clear: bool,
    },
    /// Delete an SVM and its disk
    Rm {
        /// The SVM to delete; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Skip the confirmation prompt; needed without a terminal.
        #[arg(short, long)]
        yes: bool,
    },
    /// Open an interactive terminal in an SVM
    Shell {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// Attach to this terminal, created on demand; by default a new shell-* terminal keeps the session.
        #[arg(long, conflicts_with = "program")]
        name: Option<String>,
        /// Run this plain program instead, without a kept terminal: bash, tmux or herdr.
        #[arg(long, value_parser = ["bash", "tmux", "herdr"], conflicts_with = "name")]
        program: Option<String>,
        /// Keep the SVM awake while this shell is open, also when it is idle.
        #[arg(long)]
        keep_awake: bool,
    },
    /// Run a command in an SVM and print its output and exit code
    Exec(Execution),
    /// Copy files between this computer and an SVM, as scp does
    #[command(
        after_help = format!("The SVM side is <svm>:<path>, as in scp. A copy into a directory keeps the source's name.\n\nExamples:\n  si svm cp ./notes.md build-1:{HOME}/\n  si svm cp build-1:{HOME}/out.log .\n  si svm cp -r ./site build-1:{HOME}/site\n  si svm cp -r --gitignore ./app build-1:{HOME}/app\n  echo hi | si svm cp - build-1:/tmp/hi.txt")
    )]
    Cp {
        /// The local path, - for standard input, or <svm>:<path>.
        #[arg(add = ArgValueCompleter::new(copy::path_candidates))]
        source: String,
        /// The local path, - for standard output, or <svm>:<path>.
        #[arg(add = ArgValueCompleter::new(copy::path_candidates))]
        destination: String,
        /// Copy a directory tree instead of one file.
        #[arg(short, long)]
        recursive: bool,
        /// With -r to an SVM, leave out the files that .gitignore names; .git is copied.
        #[arg(long, requires = "recursive")]
        gitignore: bool,
    },
    /// Start or wake an SVM
    Start {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Stop an SVM; its disk stays
    #[command(
        after_help = "A request to the SVM's address or an open port wakes it again, so check a stopped SVM through si svm ls, not by curl."
    )]
    Stop {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Pause an SVM; its memory and processes stay
    Pause {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Wait until an SVM reaches a state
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
    /// Print or set when an SVM sleeps: auto, off or after an idle time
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
    /// List the toolsets, or set the toolsets of an SVM
    #[command(
        after_help = "Examples:\n  si svm toolsets\n  si svm toolsets build-1 node,python\n  si svm toolsets build-1 none"
    )]
    Toolsets {
        /// The SVM whose toolsets to change; omit it to list the catalog.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// Print the address of the remote desktop of an SVM
    #[command(
        after_help = "The page is noVNC on port 6080 of the SVM; members of its organization sign in once in the browser."
    )]
    Desktop {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
    },
    /// Publish the ports of an SVM at HTTPS addresses and forward them to this computer
    Port {
        #[command(subcommand)]
        command: Port,
    },
    /// Run commands in the background in an SVM and read their output
    Job {
        #[command(subcommand)]
        command: Job,
    },
    /// Run coding agents in an SVM and talk to their sessions
    Agent {
        #[command(subcommand)]
        command: Agent,
    },
    /// Add, list, start, stop and read the services of an SVM
    #[command(subcommand_precedence_over_arg = true)]
    Service {
        /// The SVM whose services to manage; omit it for the default SVM.
        #[arg(value_name = "SVM", hide = true, add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: Service,
    },
    /// List, start, read, drive and remove the persistent terminals of an SVM
    #[command(subcommand_precedence_over_arg = true)]
    Terminal {
        /// The SVM whose terminals to manage; omit it for the default SVM.
        #[arg(value_name = "SVM", hide = true, add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: TerminalCommand,
    },
    /// Add, list, run and delete cron schedules of an SVM
    Schedule {
        #[command(subcommand)]
        command: Schedule,
    },
    /// Print the inbox settings of an SVM and its count of new messages
    #[command(args_conflicts_with_subcommands = true)]
    Inbox {
        /// The SVM whose inbox to show; omit it when a subcommand follows.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        #[command(subcommand)]
        command: Option<Inbox>,
    },
    /// Take, list, rename and delete disk snapshots of SVMs
    Snapshot {
        #[command(subcommand)]
        command: Snapshot,
    },
    /// Create and revoke links that let others call chosen paths of an SVM's API
    Grant {
        #[command(subcommand)]
        command: GrantCommand,
    },
}
