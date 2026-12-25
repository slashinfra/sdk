use std::process::Command;

fn check(name: &str) -> Result<(), Box<dyn std::error::Error>> {
    let output = Command::new("python3")
        .current_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/tests"))
        .arg("-m")
        .arg("runtime")
        .arg(format!("Runtime.{name}"))
        .env("SI_TEST_BINARY", env!("CARGO_BIN_EXE_si"))
        .output()?;
    assert!(
        output.status.success(),
        "{}\n{}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    Ok(())
}

macro_rules! process_test {
    ($name:ident) => {
        #[test]
        fn $name() -> Result<(), Box<dyn std::error::Error>> {
            check(stringify!($name))
        }
    };
}

process_test!(test_exact_command_surface_and_help);
process_test!(test_api_coverage);
process_test!(test_setup_copies_files_and_keeps_svm_only_files);
process_test!(test_recursive_roundtrip);
process_test!(test_grant_create_sends_the_chosen_life);
process_test!(test_job_start_reports_a_tool_that_did_not_start);

process_test!(test_rate_limit_and_unavailable_retries);
process_test!(test_feedback_sends_a_survey_response_without_a_telemetry_event);

process_test!(test_golden_files);
