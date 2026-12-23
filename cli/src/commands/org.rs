use crate::client;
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
    #[command(hide = true)]
    Profile {
        #[command(subcommand)]
        command: Profile,
    },
    /// Connect, list and delete the provider connections of the organization.
    #[command(hide = true)]
    Connection {
        #[command(subcommand)]
        command: ConnectionCommand,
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
    /// Create a reusable workload profile of the project.
    #[command(
        after_help = "Examples:\n  si profile create web-team --from api --default\n  si profile create ci --toolsets node,gh --connect github --env DEBUG=1 --label role=ci"
    )]
    Create {
        /// The name of the profile, unique in the project.
        name: String,
        /// Copy the settings of this SVM into the profile; fields given win.
        #[arg(long, value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        from: Option<String>,
        /// Make the profile the default of its project.
        #[arg(long)]
        default: bool,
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
        /// Attach a connection by id or name in the project; repeat it.
        #[arg(long = "connect", value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connect: Vec<String>,
        /// Inject a preset's rules with a secret, as PRESET:SECRET; repeat it.
        #[arg(long = "inject", value_name = "PRESET:SECRET")]
        inject: Vec<String>,
        /// Inject a custom header, as DOMAIN:HEADER:SECRET[:PREFIX]; repeat it.
        #[arg(long = "inject-rule", value_name = "DOMAIN:HEADER:SECRET[:PREFIX]")]
        inject_rule: Vec<String>,
        /// A label of the profile, as KEY=VALUE; repeat it.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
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
        /// Attach a connection by id or name in the project; repeat it.
        #[arg(long = "connect", value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connect: Vec<String>,
        /// Inject a preset's rules with a secret, as PRESET:SECRET; repeat it.
        #[arg(long = "inject", value_name = "PRESET:SECRET")]
        inject: Vec<String>,
        /// Inject a custom header, as DOMAIN:HEADER:SECRET[:PREFIX]; repeat it.
        #[arg(long = "inject-rule", value_name = "DOMAIN:HEADER:SECRET[:PREFIX]")]
        inject_rule: Vec<String>,
        /// A label of the profile, as KEY=VALUE; repeat it.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
        /// The toolsets: all, none or comma separated names.
        #[arg(long, value_name = "TOOLSETS", add = ArgValueCompleter::new(client::toolset_candidates))]
        toolsets: Option<String>,
    },
    /// Delete a profile. SVMs that copied its settings keep them.
    Rm {
        /// The profile id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: String,
    },
    /// Add the settings of a profile to an existing SVM; nothing is removed.
    Apply {
        /// The profile id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        profile: String,
        /// The SVM to change.
        #[arg(value_name = "SVM", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: String,
    },
    /// Set or clear the default profile of the project.
    Default {
        /// The profile id or name to make the default.
        #[arg(value_name = "NAME", required_unless_present = "none", conflicts_with = "none", add = ArgValueCandidates::new(|| client::list_candidates("/profiles", "name")))]
        name: Option<String>,
        /// Clear the default profile of the project.
        #[arg(long)]
        none: bool,
    },
}
#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
#[allow(
    clippy::large_enum_variant,
    reason = "clap reports each flag as a field of the Add variant"
)]
pub(crate) enum ConnectionCommand {
    /// Connect an account of a provider, an API token, an MCP server, an OAuth app, Tailscale or a registry.
    #[command(
        after_help = "Examples:\n  si connection add\n  si connection add sentry\n  si connection add github\n  si connection add tailscale\n  si connection add stripe --key-stdin\n  si connection add api-key --name billing --host api.example.com --key-stdin\n  si connection add mcp https://example.com/mcp\n  si connection add oauth-app --name linear --client-id ID --client-secret-stdin --issuer https://linear.app --scope read --host api.linear.app\n  si connection add registry --host ghcr.io --username octo --token-stdin\n  si connection add registry --host 123456789012.dkr.ecr.eu-west-1.amazonaws.com --role-arn arn:aws:iam::…:role/slashinfra-pull\n  si connection add registry --host europe-docker.pkg.dev --key-file sa.json"
    )]
    Add {
        /// The service, such as github, linear or sentry; without one, list them all.
        #[arg(add = ArgValueCandidates::new(|| client::provider_candidates()))]
        provider: Option<String>,
        /// The HTTPS URL of an MCP server.
        #[arg(value_name = "URL")]
        url: Option<String>,
        /// The connection name, unique in its project.
        #[arg(long)]
        name: Option<String>,
        /// A scope that the provider requests; repeat it.
        #[arg(long = "scope", value_name = "SCOPE")]
        scope: Vec<String>,
        /// The tailnet tag of a Tailscale connection.
        #[arg(long, value_name = "TAG")]
        tag: Option<String>,
        /// The OAuth client id: Tailscale finishes with it; MCP and an OAuth app use it.
        #[arg(long = "client-id", value_name = "ID")]
        client_id: Option<String>,
        /// Read the OAuth client secret from standard input.
        #[arg(long = "client-secret-stdin")]
        client_secret_stdin: bool,
        /// Read the API key from standard input; it is never a command-line argument.
        #[arg(long = "key-stdin")]
        key_stdin: bool,
        /// Read the token from standard input; it is never a command-line argument.
        #[arg(long = "token-stdin")]
        token_stdin: bool,
        /// The host for a registry host or a custom token; for a token repeat it.
        #[arg(long = "host", value_name = "HOST")]
        host: Vec<String>,
        /// The registry username for basic auth.
        #[arg(long, value_name = "USERNAME")]
        username: Option<String>,
        /// The AWS role ARN for ECR.
        #[arg(long = "role-arn", value_name = "ARN")]
        role_arn: Option<String>,
        /// The service-account JSON key file for GCP; - reads standard input.
        #[arg(long = "key-file", value_name = "FILE")]
        key_file: Option<String>,
        /// The header for a custom token, as `Authorization: Bearer` or `x-api-key`.
        #[arg(long, value_name = "HEADER")]
        header: Option<String>,
        /// The issuer URL of an OAuth app, discovered with RFC 8414.
        #[arg(long, value_name = "URL")]
        issuer: Option<String>,
        /// The authorization URL of an OAuth app.
        #[arg(long = "authorize-url", value_name = "URL")]
        authorize_url: Option<String>,
        /// The token URL of an OAuth app.
        #[arg(long = "token-url", value_name = "URL")]
        token_url: Option<String>,
        /// Print the connection id and link and return without waiting.
        #[arg(long = "no-wait")]
        no_wait: bool,
    },
    /// List the connections of the project.
    Ls,
    /// Show one connection by id or name.
    Show {
        /// The connection id or name.
        #[arg(value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connection: String,
    },
    /// Rename a connection.
    Rename {
        /// The connection id or name.
        #[arg(value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connection: String,
        /// The new name, unique in the project.
        name: String,
    },
    /// Reconnect a connection that needs a person.
    Reconnect {
        /// The connection id or name.
        #[arg(value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connection: String,
    },
    /// Delete a connection and its tokens; detach it from every SVM first.
    Rm {
        /// The connection id or name.
        #[arg(value_name = "NAME", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connection: String,
    },
    /// Attach connections to an SVM, or to every SVM with a label.
    #[command(
        override_usage = "si connection attach <SVM> <NAME>...\n       si connection attach --label KEY=VALUE <NAME>..."
    )]
    Attach {
        /// Every SVM with this label instead of one SVM; repeat it to narrow.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
        /// The SVM to change.
        #[arg(value_name = "SVM", required_unless_present = "label", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The connection ids or names to attach; repeat them.
        #[arg(value_name = "NAME", required_unless_present = "label", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connections: Vec<String>,
    },
    /// Detach connections from an SVM, or from every SVM with a label.
    #[command(
        override_usage = "si connection detach <SVM> <NAME>...\n       si connection detach --label KEY=VALUE <NAME>..."
    )]
    Detach {
        /// Every SVM with this label instead of one SVM; repeat it to narrow.
        #[arg(long = "label", value_name = "KEY=VALUE")]
        label: Vec<String>,
        /// The SVM to change.
        #[arg(value_name = "SVM", required_unless_present = "label", add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The connection ids or names to detach; repeat them.
        #[arg(value_name = "NAME", required_unless_present = "label", add = ArgValueCandidates::new(|| client::list_candidates("/connections", "name")))]
        connections: Vec<String>,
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
