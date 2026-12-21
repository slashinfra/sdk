use crate::client;
use clap::Subcommand;
use clap_complete::engine::ArgValueCandidates;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
#[allow(
    clippy::large_enum_variant,
    reason = "clap reports each flag as a field of the Create variant"
)]
pub(crate) enum Snapshot {
    /// Take a snapshot of an SVM's disk.
    #[command(group(clap::ArgGroup::new("local_source").args(["dockerfile", "image"]).multiple(true)))]
    Create {
        /// The SVM to use; defaults to the one set with si svm default.
        #[arg(conflicts_with_all = ["image", "dockerfile", "archive"], add = ArgValueCandidates::new(client::svm_candidates))]
        svm: Option<String>,
        /// The snapshot name; by default the SVM name or id and a timestamp.
        #[arg(long)]
        name: Option<String>,
        /// Create the snapshot from an image, such as postgres:17: the local image of that name when this computer has one, else the registry's
        #[arg(long, value_name = "REF", conflicts_with_all = ["dockerfile", "archive", "svm"])]
        image: Option<String>,
        /// Build a Dockerfile with the container engine of this computer and create the snapshot from it: a directory with a Dockerfile, or the file
        #[arg(long, value_name = "PATH", conflicts_with_all = ["image", "archive", "svm"])]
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
        /// Create the snapshot from a docker save or OCI layout tar; - reads standard input
        #[arg(long, value_name = "TAR", conflicts_with_all = ["image", "dockerfile", "svm"])]
        archive: Option<String>,
        /// The registry connection of --image: an id or host; by default the one for the image's host
        #[arg(long, value_name = "CONNECTION", requires = "image")]
        registry: Option<String>,
        /// Wait until the snapshot is ready or has failed.
        #[arg(long)]
        wait: bool,
        /// Give up waiting after this many seconds; 300 by default.
        #[arg(long, requires = "wait")]
        timeout: Option<u64>,
    },
    /// List the snapshots of the project, newest first.
    Ls,
    /// Rename a snapshot.
    Rename {
        /// The snapshot id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: String,
        /// The new name of the snapshot.
        name: String,
    },
    /// Delete a snapshot that no SVM uses.
    Rm {
        /// The snapshot id or name.
        #[arg(add = ArgValueCandidates::new(|| client::list_candidates("/snapshots", "name")))]
        snapshot: String,
        /// Skip the confirmation prompt; needed without a terminal.
        #[arg(short, long)]
        yes: bool,
    },
}
