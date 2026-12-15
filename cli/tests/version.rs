use std::process::Command;

#[test]
fn version_needs_no_config_or_network() -> Result<(), Box<dyn std::error::Error>> {
    for flag in ["--version", "-V"] {
        let output = Command::new(env!("CARGO_BIN_EXE_si"))
            .arg(flag)
            .env("SI_CONFIG_DIR", "/dev/null/config")
            .env("SI_API_URL", "http://127.0.0.1:1")
            .output()?;
        assert_eq!(output.status.code(), Some(0));
        assert_eq!(
            String::from_utf8(output.stdout)?,
            format!("{}\n", env!("CARGO_PKG_VERSION"))
        );
        assert_eq!(String::from_utf8(output.stderr)?, "");
    }
    Ok(())
}

#[test]
fn build_identity_is_available_without_config() -> Result<(), Box<dyn std::error::Error>> {
    let output = Command::new(env!("CARGO_BIN_EXE_si"))
        .arg("--build-info")
        .env("SI_CONFIG_DIR", "/dev/null/config")
        .output()?;
    assert_eq!(output.status.code(), Some(0));
    let value: serde_json::Value = serde_json::from_slice(&output.stdout)?;
    assert_eq!(value["version"], env!("CARGO_PKG_VERSION"));
    assert_eq!(value["source_commit"], env!("SI_SOURCE_SHA"));
    assert_eq!(value["target"], env!("SI_TARGET"));
    Ok(())
}
