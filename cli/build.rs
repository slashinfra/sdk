use std::process::Command;

// Build scripts read cargo's variables.
#[allow(clippy::disallowed_methods)]
fn main() {
    println!("cargo:rerun-if-env-changed=SI_SOURCE_SHA");
    let source = std::env::var("SI_SOURCE_SHA").unwrap_or_else(|_| {
        Command::new("git")
            .args(["rev-parse", "HEAD"])
            .output()
            .ok()
            .filter(|output| output.status.success())
            .map_or_else(
                || "unknown".to_owned(),
                |output| String::from_utf8_lossy(&output.stdout).trim().to_owned(),
            )
    });
    println!("cargo:rustc-env=SI_SOURCE_SHA={source}");
    if let Ok(target) = std::env::var("TARGET") {
        println!("cargo:rustc-env=SI_TARGET={target}");
    }
}
