use crate::{client, resources};
use clap::Subcommand;
use clap_complete::engine::{ArgValueCandidates, ArgValueCompleter};

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum OrgCommand {
    /// Create, list and delete projects.
    Project {
        #[command(subcommand)]
        command: Project,
    },
    /// Create, list, replace and delete write-only secrets.
    Secret {
        #[command(subcommand)]
        command: Secret,
    },
    /// The SSH public keys that every SVM of the organization accepts
    SshKey {
        #[command(subcommand)]
        command: SshKey,
    },
    /// Create, list, show, change and delete reusable workload profiles.
    Profile {
        #[command(subcommand)]
        command: Profile,
    },
    /// Connect, list and delete the provider connections of the organization.
    Connection {
        #[command(subcommand)]
        command: ConnectionCommand,
    },
    /// Create, list, read, delete, branch, back up and set a password of a database.
    Db {
        #[command(subcommand)]
        command: Db,
    },
    /// Read the audit log of the organization, newest first.
    Audit {
        /// Only the rows of this action, such as project.create.
        #[arg(long)]
        action: Option<String>,
        /// Only the rows of this actor: user:<id>, key:<id>, node:<name>, operator or system.
        #[arg(long, value_name = "ACTOR")]
        actor: Option<String>,
        /// Only the rows at or after this duration back: 1h, 7d or seconds.
        #[arg(long, value_name = "DURATION")]
        from: Option<String>,
        /// Only the rows before this duration back: 1h, 7d or seconds.
        #[arg(long, value_name = "DURATION")]
        to: Option<String>,
    },
    /// Print the usage of the project: run time, CPU, memory, disk, network and storage
    Usage {
        /// The first time: an RFC 3339 time or a date such as 2026-12-01.
        #[arg(long, value_name = "TIME")]
        from: Option<String>,
        /// The last time: an RFC 3339 time or a date such as 2026-12-01.
        #[arg(long, value_name = "TIME")]
        to: Option<String>,
    },
    /// Connect, list, rotate and delete the S3 buckets of the organization.
    #[command(hide = true)]
    Storage {
        #[command(subcommand)]
        command: Storage,
    },
    /// Create, list and delete compute and storage pools.
    #[command(hide = true)]
    Pool {
        #[command(subcommand)]
        command: Pool,
    },
    /// Mint a join token and list, drain or revoke the nodes of the organization.
    #[command(hide = true)]
    Node {
        #[command(subcommand)]
        command: Node,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Project {
    /// Create a project and print its name.
    Create {
        /// The name: lowercase letters, digits and hyphens, at most 32 characters.
        name: String,
    },
    /// Print the access rules of a project; replace them with the JSON object of a file.
    Rules {
        /// The project id or name.
        #[arg(add = ArgValueCandidates::new(client::project_candidates))]
        project: String,
        /// Replace the rules with this file of `{"rules": [...]}`; - reads standard input.
        #[arg(long, value_name = "FILE")]
        set: Option<String>,
    },
    /// List the projects of the organization, oldest first.
    Ls,
    /// Print one project: its id, name and creation time
    Get {
        /// The project id or name.
        #[arg(add = ArgValueCandidates::new(client::project_candidates))]
        project: String,
    },
    /// Rename a project; its id and resources stay
    Rename {
        /// The project id or name.
        #[arg(add = ArgValueCandidates::new(client::project_candidates))]
        project: String,
        /// The new name: lowercase letters, digits and hyphens, at most 32 characters.
        name: String,
    },
    /// Delete a project that holds no SVM, snapshot, secret, profile or schedule.
    Rm {
        /// The project id or name.
        #[arg(add = ArgValueCandidates::new(client::project_candidates))]
        project: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Storage {
    /// Connect an S3-compatible bucket; the secret key comes from standard input only.
    #[command(
        after_help = "Examples:\n  printf '%s' \"$SECRET\" | si org storage connect --endpoint https://s3.example.com --region us-east-1 --bucket example --access-key-id AKIA... --secret-key-stdin"
    )]
    Connect {
        /// The S3 endpoint, with `https` and no credentials.
        #[arg(long)]
        endpoint: String,
        /// The region that signs the requests.
        #[arg(long)]
        region: String,
        /// The bucket that holds the machines, snapshots and bases.
        #[arg(long)]
        bucket: String,
        /// The prefix inside the bucket; the bucket root when empty.
        #[arg(long, default_value = "")]
        prefix: String,
        /// The id of a key pair that may read and write below the prefix.
        #[arg(long = "access-key-id", value_name = "ID")]
        access_key_id: String,
        /// Read the secret access key from standard input; it is never a command-line argument.
        #[arg(long = "secret-key-stdin")]
        secret_key_stdin: bool,
    },
    /// List the buckets of the organization with their probe status.
    List,
    /// Replace the key pair of a bucket; the new secret key comes from standard input only.
    Rotate {
        /// The connection id, `stc_` and ten symbols.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/storage/connections", "id")))]
        connection: String,
        #[arg(long = "access-key-id", value_name = "ID")]
        access_key_id: String,
        #[arg(long = "secret-key-stdin")]
        secret_key_stdin: bool,
    },
    /// Delete a bucket connection that no pool stores in.
    Delete {
        /// The connection id, `stc_` and ten symbols.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/storage/connections", "id")))]
        connection: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Pool {
    /// Create a pool in one region on an active bucket.
    Create {
        /// The name: lowercase letters, digits and hyphens, at most 32 characters.
        name: String,
        /// The region that the pool's machines are placed in.
        #[arg(long)]
        region: String,
        /// The id of the active storage connection of the pool.
        #[arg(long, add = ArgValueCandidates::new(|| client::list_candidates("/storage/connections", "id")))]
        storage: String,
        /// The most machines of the pool; the plan limit by default.
        #[arg(long = "max-machines", value_name = "N")]
        max_machines: Option<u32>,
        /// The most nodes of the pool; the plan limit by default.
        #[arg(long = "max-nodes", value_name = "N")]
        max_nodes: Option<u32>,
    },
    /// List the organization's pools and the platform pool.
    List,
    /// Delete a pool that no node or machine references.
    Delete {
        /// The pool id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/pools", "name")))]
        pool: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Node {
    /// Mint a single-use join token for a pool and print its install command once.
    Token {
        /// The pool id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/pools", "name")))]
        pool: String,
        /// The life of the token as 1h, 15m or seconds; 900 s by default.
        #[arg(long, value_name = "DURATION")]
        ttl: Option<String>,
    },
    /// List the nodes of the organization's pools.
    List,
    /// Set a node to draining: no new machines, its machines stay.
    Drain {
        /// The node name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/nodes", "name")))]
        node: String,
    },
    /// End a node for good; `--reason retired` keeps its older checkpoints adoptable.
    Revoke {
        /// The node name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/nodes", "name")))]
        node: String,
        /// Why the node ends: `retired` or `compromise`.
        #[arg(long, value_parser = ["retired", "compromise"])]
        reason: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Db {
    /// Create a Postgres database and print its connection, password included, once.
    Create {
        /// The name; the machine is `db-<name>`.
        name: String,
        /// The base memory of every branch in MiB: 512 to 16384 in steps of 512.
        #[arg(long, value_name = "MIB", value_parser = resources::database_memory_mib, add = ArgValueCandidates::new(resources::database_memory_candidates))]
        size: Option<u32>,
        /// The pool id or name; the organization default pool by default.
        #[arg(long, hide = true, add = ArgValueCandidates::new(|| client::list_candidates("/pools", "name")))]
        pool: Option<String>,
    },
    /// List the databases of the project.
    Ls,
    /// Show one database, its branches and its connection without the password.
    Get {
        /// The database name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/databases", "name")))]
        name: String,
    },
    /// Delete a database, its branches, backups and passwords.
    Rm {
        /// The database name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/databases", "name")))]
        name: String,
        /// Delete only this branch and its password; main is the database itself
        #[arg(long, value_name = "BRANCH")]
        branch: Option<String>,
        /// Skip the confirmation prompt; needed without a terminal.
        #[arg(short, long)]
        yes: bool,
    },
    /// Create a branch of a database; print its connection, password included, once.
    Branch {
        /// The database name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/databases", "name")))]
        database: String,
        /// The branch name.
        name: String,
        /// The branch to fork; `main` by default.
        #[arg(long)]
        from: Option<String>,
        /// A backup snapshot of this database to start the branch from.
        #[arg(long, conflicts_with = "from")]
        snapshot: Option<String>,
    },
    /// List the backups of a database, or schedule them with --cron and --keep.
    Backup {
        /// The database name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/databases", "name")))]
        database: String,
        /// A five-field cron for the backup schedule.
        #[arg(long, requires = "keep")]
        cron: Option<String>,
        /// How many backups the schedule keeps, 1 to 100.
        #[arg(
            long,
            requires = "cron",
            value_parser = clap::value_parser!(u32).range(1..=100)
        )]
        keep: Option<u32>,
    },
    /// Set a new password of a branch and print it once.
    Password {
        /// The database name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/databases", "name")))]
        database: String,
        /// The branch name; `main` by default.
        branch: Option<String>,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Secret {
    /// Create a secret; the value comes from standard input only.
    Create {
        /// The name of the secret, unique in the project.
        name: String,
        /// An optional note about the secret, at most 200 characters.
        #[arg(long)]
        description: Option<String>,
    },
    /// List the secrets of the project, by name.
    Ls,
    /// Change the description of a secret; empty text clears it.
    Describe {
        /// The secret id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/secrets", "name")))]
        secret: String,
        /// The new description; empty text clears it.
        text: String,
    },
    /// Replace the value of a secret; the value comes from standard input only.
    Replace {
        /// The secret id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/secrets", "name")))]
        secret: String,
    },
    /// Delete a secret that no SVM or profile references.
    Rm {
        /// The secret id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/secrets", "name")))]
        secret: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum Profile {
    /// List the workload profiles of the project, by name.
    Ls,
    /// Create a profile of environment, inbox and domain filter settings.
    Create {
        /// The name of the profile, unique in the project.
        name: String,
        /// An environment variable of the profile, as KEY=VALUE; repeat it.
        #[arg(long = "env", value_name = "KEY=VALUE")]
        env: Vec<String>,
        /// Turn the profile's inbox on.
        #[arg(long)]
        email: bool,
        /// An exact sender address that the inbox accepts; repeat it. Implies --email.
        #[arg(long = "allow-sender", value_name = "ADDRESS")]
        allow_sender: Vec<String>,
        /// Turn the profile's domain filter on.
        #[arg(long = "egress-filter")]
        egress_filter: bool,
        /// A destination that the filter permits; repeat it. An exact hostname or `*.domain`.
        #[arg(long = "allow-domain", value_name = "DOMAIN")]
        allow_domain: Vec<String>,
        /// Attach a GitHub connection: a connection id or account; without a value, the only one.
        #[arg(long, value_name = "CONNECTION", num_args = 0..=1, default_missing_value = "", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "account")))]
        github: Option<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(long, value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// Show one profile by id or name.
    Show {
        /// The profile id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: String,
    },
    /// Change the fields of a profile. An omitted field keeps its value.
    Update {
        /// The profile id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: String,
        /// A new unique name for the profile.
        #[arg(long)]
        name: Option<String>,
        /// Replace the environment with these KEY=VALUE pairs; repeat the flag.
        #[arg(long = "env", value_name = "KEY=VALUE")]
        env: Vec<String>,
        /// Turn the profile's inbox on.
        #[arg(long, conflicts_with = "no_email")]
        email: bool,
        /// Turn the profile's inbox off.
        #[arg(long = "no-email", conflicts_with = "email")]
        no_email: bool,
        /// Replace the sender rule with these exact addresses; repeat the flag. Without the flag the current rule stays.
        #[arg(long = "allow-sender", value_name = "ADDRESS")]
        allow_sender: Vec<String>,
        /// Turn the domain filter on.
        #[arg(long = "egress-filter", conflicts_with = "no_egress_filter")]
        egress_filter: bool,
        /// Turn the domain filter off.
        #[arg(long = "no-egress-filter", conflicts_with = "egress_filter")]
        no_egress_filter: bool,
        /// Replace the permitted domains with these; repeat the flag.
        #[arg(long = "allow-domain", value_name = "DOMAIN")]
        allow_domain: Vec<String>,
        /// Attach a GitHub connection: a connection id or account; without a value, the only one.
        #[arg(long, value_name = "CONNECTION", num_args = 0..=1, default_missing_value = "", conflicts_with = "no_github", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "account")))]
        github: Option<String>,
        /// Remove the GitHub connection.
        #[arg(long = "no-github", conflicts_with = "github")]
        no_github: bool,
        /// The toolsets: all, none or comma separated names.
        #[arg(long, value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// Delete a profile. SVMs that copied it keep their settings.
    Rm {
        /// The profile id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum ConnectionCommand {
    /// Connect an account of a provider to the organization.
    #[command(after_help = "Examples:\n  si org connection add github")]
    Add {
        /// The provider to connect: github.
        #[arg(add = ArgValueCandidates::new(|| client::fixed_candidates(&["github"])))]
        provider: String,
    },
    /// List the connections of the organization.
    Ls,
    /// Delete a connection and its tokens; an SVM that references it blocks the delete.
    Rm {
        /// The connection id, as listed by si org connection ls.
        #[arg(value_name = "CONNECTION", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "id")))]
        connection: String,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum SshKey {
    /// Add a public key from a file or standard input.
    Add {
        /// The public key file; without it, ~/.ssh/id_ed25519.pub, or - for standard input.
        #[allow(clippy::doc_markdown)]
        file: Option<String>,
        /// The name that lists show; the key's comment or type by default.
        #[arg(long)]
        name: Option<String>,
    },
    /// List the SSH keys of the organization.
    Ls,
    /// Remove a key by id, fingerprint or name.
    Rm {
        /// The key id, fingerprint or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/ssh-keys", "name")))]
        key: String,
    },
}
