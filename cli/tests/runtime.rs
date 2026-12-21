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
process_test!(test_cli_schema_describes_commands);
process_test!(test_api_coverage);
process_test!(test_help_sections);
process_test!(test_hints_name_real_commands);
process_test!(test_user_agent_and_cli_outdated);
process_test!(test_ls_label_filter);
process_test!(test_completion_svm_names);
process_test!(test_completion_project_names);
process_test!(test_completion_subcommands);
process_test!(test_completion_survives_a_down_api);
process_test!(test_completion_registration_script);
process_test!(test_svm_commands);
process_test!(test_svm_get_cache_and_errors);
process_test!(test_svm_labels_in_outputs);
process_test!(test_create_help_and_rm_answer);
process_test!(test_create_flags);
process_test!(test_toolsets);
process_test!(test_toolset_missing_hint);
process_test!(test_svm_list_wait_and_project);
process_test!(test_project_flag_scopes_every_project_command);
process_test!(test_projects);
process_test!(test_project_rules);
process_test!(test_storage_connections);
process_test!(test_pools);
process_test!(test_nodes);
process_test!(test_audit);
process_test!(test_default_svm);
process_test!(test_default_svm_is_the_only_svm);
process_test!(test_use_without_a_name);
process_test!(test_rm_never_picks_the_only_svm);
process_test!(test_use_without_a_name_picks_under_a_terminal);
process_test!(test_desktop_prints_the_novnc_address_of_the_named_or_default_svm);
process_test!(test_svm_host_forms_follow_the_saved_template);
process_test!(test_ports);
process_test!(test_grants);
process_test!(test_forward);
process_test!(test_forward_stdio);
process_test!(test_snapshots);
process_test!(test_create_from_registry_image);
process_test!(test_create_from_registry_image_reused);
process_test!(test_missing_registry_image_prints_the_catalog_fix);
process_test!(test_create_from_archive_spools_and_uploads);
process_test!(test_snapshot_create_from_image_wait_and_archive_stdin);
process_test!(test_snapshot_ls_image_column_and_failed_snapshot);
process_test!(test_create_interrupted_wait_stops_without_stopping_snapshot);
process_test!(test_create_from_dockerfile_builds_exports_and_uploads);
process_test!(test_snapshot_create_from_dockerfile_file_uses_its_directory_as_context);
process_test!(test_dockerfile_works_with_each_engine);
process_test!(test_dockerfile_engine_messages);
process_test!(test_image_with_no_running_engine_uses_registry);
process_test!(test_image_absent_locally_uses_registry_with_running_engine);
process_test!(test_create_from_local_only_image_exports_and_uploads);
process_test!(test_create_from_local_image_with_registry_digest_uses_registry);
process_test!(test_local_image_registry_refusal_falls_back_to_export);
process_test!(test_local_image_registry_async_refusal_falls_back_to_export);
process_test!(test_exported_image_platform_check_refuses_arm64);
process_test!(test_connection_add_registry);
process_test!(test_exec_and_job_user_flags);
process_test!(test_create_with_registry_connection_and_source_conflicts);
process_test!(test_inbox);
process_test!(test_inbox_wake);
process_test!(test_inbox_telegram);
process_test!(test_inbox_messages);
process_test!(test_schedules);
process_test!(test_name_cache_is_filled_and_cleared);
process_test!(test_svm_sleep);
process_test!(test_connections);
process_test!(test_profiles);
process_test!(test_secrets);
process_test!(test_ssh_keys);
process_test!(test_exec_bytes_status_and_query);
process_test!(test_cwd_resolves_like_cp_and_names_a_missing_directory);
process_test!(test_exec_leaves_an_open_socket_stdin_unread);
process_test!(test_usage_errors);
process_test!(test_file_transfers);
process_test!(test_jobs);
process_test!(test_svc);
process_test!(test_followed_job_log_exits_zero_and_remote_failures);
process_test!(test_limit_hints);
process_test!(test_limits_and_binary_stream_errors);
process_test!(test_agent_sessions_and_run);
process_test!(test_svm_terminal_commands);
process_test!(test_shell_persistent_start_and_clean_exit);
process_test!(test_shell_generated_name_creates_without_listing);
process_test!(test_shell_failed_first_connect_removes_the_generated_terminal);
process_test!(test_shell_persistent_reconnect_reattaches);
process_test!(test_shell_persistent_named_terminals);
process_test!(test_shell_persistent_gives_up_and_keeps_the_terminal);
process_test!(test_shell_sleep_names_the_session_and_the_flag);
process_test!(test_shell_persistent_local_exit_ends_the_generated_terminal);
process_test!(test_agent_attach_opens_the_session_terminal);
process_test!(test_terminal_pipe_refusal);
process_test!(test_terminal_websocket_and_restore);
process_test!(test_terminal_first_connect_fails);
process_test!(test_terminal_reconnect_status_and_ctrl_c);
process_test!(test_terminal_reconnect_resets_modes_and_kitty_ctrl_c);
process_test!(test_terminal_reconnect_resumes);
process_test!(test_terminal_reconnect_gives_up);
process_test!(test_terminal_sleep_close_ends_without_reconnect);
process_test!(test_terminal_silent_connection_reconnects);
process_test!(test_terminal_keep_awake_sends_presence);
process_test!(test_terminal_authentication_failure_restores_mode);
process_test!(test_terminal_websocket_with_a_private_ca);
process_test!(test_shell_cleanup_returns_before_the_server_answers);
process_test!(test_recursive_roundtrip);

process_test!(test_followed_log_failure_returns_while_job_runs);

process_test!(test_followed_log_flushes_partial_output_before_job_end);
process_test!(test_piped_commands_use_json);
process_test!(test_error_exit_codes);
process_test!(test_rate_limit_and_unavailable_retries);
process_test!(test_svm_host_text_refusal_names_its_code);
process_test!(test_redirect_and_non_json_answers);
process_test!(test_api_refusal_names_the_fix_the_permanent_fix_and_the_docs_page);
process_test!(test_usage_error_appends_its_docs_page);
process_test!(test_svm_host_comes_from_the_api_url);
process_test!(test_machine_404_names_the_svm);
process_test!(test_whoami_shows_the_key_shape);
process_test!(test_telemetry_payload_and_no_argument_leak);
process_test!(test_telemetry_reports_the_api_error_code_and_command_path);
process_test!(test_telemetry_is_disabled_by_config_and_both_environment_switches);
process_test!(test_telemetry_notice_prints_once_and_its_run_sends_nothing);
process_test!(test_telemetry_notice_needs_a_terminal);
process_test!(test_telemetry_exempt_commands_send_nothing_and_show_no_notice);
process_test!(test_ssh_setup);
process_test!(test_telemetry_off_deletes_the_install_id_and_on_restores_it);
process_test!(test_telemetry_does_not_block_the_foreground);
process_test!(test_telemetry_dead_endpoint_adds_at_most_a_second);
process_test!(test_feedback_sends_a_survey_response_without_a_telemetry_event);
process_test!(test_feedback_reads_standard_input_and_enforces_its_limits);
process_test!(test_feedback_a_failed_send);
process_test!(test_feedback_goes_to_the_product_survey_by_default);
process_test!(test_completion_copy_paths);
process_test!(test_completion_copy_paths_wake_nothing_and_survive_a_down_api);
process_test!(test_completion_flag_values);
process_test!(test_completion_toolsets_with_a_down_api);
process_test!(test_copy_into_a_directory_keeps_the_file_name);
process_test!(test_copy_names_the_local_path_and_shows_examples);
process_test!(test_copy_without_a_colon_names_both_operands);
process_test!(test_copy_remote_home_tilde_is_the_guest_home);
process_test!(test_copy_missing_remote_paths_name_the_path);
process_test!(test_copy_into_an_existing_directory_keeps_the_name);
process_test!(test_copy_of_a_remote_directory_needs_recursive);
process_test!(test_recursive_upload_nests_in_an_existing_directory);
process_test!(test_recursive_download_nests_in_an_existing_directory);
process_test!(test_github);

// --- W2 ---
process_test!(test_error_fixes_match_the_action);
process_test!(test_forward_stdio_resolves_named_hosts);
// --- W1 ---
process_test!(test_service_grammar);
process_test!(test_terminal_grammar);
process_test!(test_help_usage_shows_service_and_svm);
process_test!(test_service_json_rows_and_table);
process_test!(test_service_mutations_and_rm_json);
process_test!(test_svm_stop_help_wake_note);
// --- W3 ---
process_test!(test_snapshot_create_wait);
process_test!(test_rm_confirmation);
process_test!(test_snapshot_rm_confirmation);
// --- A2 ---
process_test!(test_golden_files);
// --- A4 ---
process_test!(test_schema_inlines_refs_and_ignores_json);
