use clap::Subcommand;

#[derive(Subcommand)]
#[command(disable_help_subcommand = true)]
pub(crate) enum TelemetryCommand {
    /// Print whether anonymous usage data is on, and why it is off.
    Status,
    /// Turn anonymous usage data on.
    On,
    /// Turn anonymous usage data off.
    Off,
}
