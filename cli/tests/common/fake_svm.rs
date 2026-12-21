#![allow(dead_code)]

use crate::support::{FakeServer, Reply, Request, Result, discovery};
use serde_json::json;
use std::{
    collections::HashMap,
    fs,
    path::{Path, PathBuf},
    process::Command,
    sync::{Arc, Mutex},
};

pub(crate) const SVM_ID: &str = "0123456789";
pub(crate) const API_KEY: &str = "si_key_abcdefghijklmnopqrst.fixture-secret";

struct State {
    remote_home: PathBuf,
    version: String,
    fail_put_match: Option<String>,
    failed_put: bool,
    jobs: HashMap<String, String>,
    job_outputs: HashMap<String, Vec<u8>>,
    next_job: u64,
    job_scripts: Vec<Vec<String>>,
    exec_scripts: Vec<String>,
    path_env: String,
}

pub(crate) struct FakeSvm {
    server: FakeServer,
    state: Arc<Mutex<State>>,
}

impl FakeSvm {
    pub(crate) fn start(remote_home: &Path) -> Result<Self> {
        Self::new(remote_home, None)
    }

    #[allow(clippy::disallowed_methods)]
    pub(crate) fn new(remote_home: &Path, path_env: Option<String>) -> Result<Self> {
        fs::create_dir_all(remote_home)?;
        let inherited = std::env::var("PATH").unwrap_or_default();
        let path_env = path_env.unwrap_or_else(|| {
            format!("{inherited}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin")
        });
        let state = Arc::new(Mutex::new(State {
            remote_home: remote_home.to_path_buf(),
            version: env!("CARGO_PKG_VERSION").to_owned(),
            fail_put_match: None,
            failed_put: false,
            jobs: HashMap::new(),
            job_outputs: HashMap::new(),
            next_job: 12,
            job_scripts: Vec::new(),
            exec_scripts: Vec::new(),
            path_env,
        }));
        let handler_state = Arc::clone(&state);
        let server = FakeServer::start(move |request, base, problems| {
            handle(&handler_state, request, base, problems)
        });
        Ok(Self { server, state })
    }

    pub(crate) fn base(&self) -> &str {
        &self.server.base
    }

    pub(crate) fn with_version(self, version: &str) -> Self {
        if let Ok(mut state) = self.state.lock() {
            state.version = version.to_owned();
        }
        self
    }

    pub(crate) fn fail_put_once(self, needle: &str) -> Self {
        if let Ok(mut state) = self.state.lock() {
            state.fail_put_match = Some(needle.to_owned());
        }
        self
    }

    pub(crate) fn requests(&self) -> Vec<Request> {
        self.server.requests()
    }

    pub(crate) fn job_scripts(&self) -> Vec<Vec<String>> {
        self.state
            .lock()
            .map_or_default(|state| state.job_scripts.clone())
    }

    /// Commands that went through the exec route (`/bin/bash -c`) other than `si` itself.
    pub(crate) fn exec_scripts(&self) -> Vec<String> {
        self.state
            .lock()
            .map_or_default(|state| state.exec_scripts.clone())
    }

    pub(crate) fn clear_job_scripts(&self) -> Result<()> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| "fake SVM state lock failed")?;
        state.job_scripts.clear();
        Ok(())
    }
}

fn handle(
    state: &Arc<Mutex<State>>,
    request: &Request,
    base: &str,
    problems: &mut Vec<String>,
) -> Reply {
    if let Some(reply) = discovery(request, base) {
        return reply;
    }
    let path_only = request
        .path
        .split('?')
        .next()
        .unwrap_or(request.path.as_str());
    if request.method == "POST" && path_only == "/oauth2/token" {
        return Reply::json(
            200,
            json!({"access_token": "fixture-key", "token_type": "Bearer", "expires_in": 900}),
        );
    }
    if path_only == "/svms" {
        return Reply::json(
            200,
            json!({"svms": [{"id": SVM_ID, "name": "web", "state": "running"}], "next_cursor": null}),
        );
    }
    if path_only.starts_with("/svms/") {
        return Reply::json(
            200,
            json!({"id": SVM_ID, "name": "web", "state": "running"}),
        );
    }
    if path_only == "/usr/bin/job" {
        let args = query_values(&request.path, "arg");
        let Ok(mut state) = state.lock() else {
            return Reply::empty(500);
        };
        if args.first().map(String::as_str) == Some("-q") && request.method == "POST" {
            let number = state.next_job;
            state.next_job = state.next_job.saturating_add(1);
            let script = String::from_utf8_lossy(&request.body).into_owned();
            state.jobs.insert(number.to_string(), script);
            return Reply::bytes(200, format!("{number}\n").into_bytes());
        }
        if args.first().map(String::as_str) == Some("wait") {
            let number = args.get(1).cloned().unwrap_or_default();
            let script = state.jobs.remove(&number).unwrap_or_default();
            return match run_remote_si(&mut state, &script, problems) {
                Ok((code, output)) => {
                    state.job_outputs.insert(number.clone(), output);
                    // The guest's `job wait` prints a status line; the job's output is in its log.
                    Reply::bytes(
                        200,
                        format!("job {number} exited: code {code}, 0.0s\n").into_bytes(),
                    )
                    .with_header("X-Exit-Code", &code.to_string())
                }
                Err(error) => {
                    problems.push(error.to_string());
                    Reply::empty(500)
                }
            };
        }
        return Reply::bytes(200, Vec::new());
    }
    if path_only == "/bin/bash" {
        let args = query_values(&request.path, "arg");
        if args.first().map(String::as_str) == Some("-c")
            && let Some(command) = args.get(1)
        {
            // The exec route runs in the SVM's environment (its HOME, PATH and si), like a job, and returns the command's output.
            let Ok(mut state) = state.lock() else {
                return Reply::empty(500);
            };
            let result = if command.starts_with("si ") {
                run_remote_si(&mut state, command, problems)
            } else {
                state.exec_scripts.push(command.clone());
                let translated =
                    command.replace("/home/user", &state.remote_home.to_string_lossy());
                let mut shell = remote_command(&state, "/bin/bash");
                shell.args(["-c", &translated]);
                shell.output().map(finish_remote_output).map_err(Into::into)
            };
            return match result {
                Ok((code, output)) => {
                    Reply::bytes(200, output).with_header("X-Exit-Code", &code.to_string())
                }
                Err(error) => {
                    problems.push(error.to_string());
                    Reply::empty(500)
                }
            };
        }
        return Reply::bytes(200, Vec::new()).with_header("X-Exit-Code", "1");
    }
    let Ok(mut state) = state.lock() else {
        return Reply::empty(500);
    };
    if request.method == "GET"
        && let Some(number) = path_only
            .strip_prefix("/var/log/jobs/")
            .and_then(|rest| rest.strip_suffix(".log"))
    {
        return match state.job_outputs.get(number) {
            Some(output) => Reply::bytes(200, output.clone()),
            None => Reply::json(
                404,
                json!({"error": "Nothing exists at this address.", "code": "not_found"}),
            ),
        };
    }
    let Some(remote) = remote_file_path(&state, &request.path) else {
        return Reply::json(
            404,
            json!({"error": "Nothing exists at this address.", "code": "not_found"}),
        );
    };
    if request.method == "PUT" {
        if let Some(needle) = &state.fail_put_match
            && !state.failed_put
            && request.path.contains(needle)
        {
            state.failed_put = true;
            return Reply::bytes(500, b"upload failed".to_vec());
        }
        if let Some(parent) = remote.parent()
            && let Err(error) = fs::create_dir_all(parent)
        {
            problems.push(error.to_string());
            return Reply::empty(500);
        }
        if let Err(error) = fs::write(&remote, &request.body) {
            problems.push(error.to_string());
            return Reply::empty(500);
        }
        return Reply::bytes(201, Vec::new());
    }
    if request.method == "GET" {
        return match fs::read(&remote) {
            Ok(bytes) => Reply::bytes(200, bytes)
                .with_header("Content-Type", "application/octet-stream")
                .with_header("Accept-Ranges", "bytes"),
            Err(_) => Reply::json(
                404,
                json!({"error": "Nothing exists at this address.", "code": "not_found"}),
            ),
        };
    }
    Reply::json(
        404,
        json!({"error": "Nothing exists at this address.", "code": "not_found"}),
    )
}

fn remote_command(state: &State, program: &str) -> Command {
    let mut command = Command::new(program);
    command
        .env("HOME", &state.remote_home)
        .env("XDG_DATA_HOME", state.remote_home.join(".local/share"))
        .env("SI_CONFIG_DIR", state.remote_home.join(".config/si"))
        .env("SI_TELEMETRY", "0")
        .env("NO_COLOR", "1")
        .env("PATH", &state.path_env)
        .env_remove("SI_API_KEY")
        .env_remove("SI_PROJECT")
        .env_remove("SI_JSON")
        .env_remove("SI_TEST_SVM_ORIGIN")
        .env_remove("SSH_CONNECTION")
        .env_remove("SSH_TTY");
    command
}

fn finish_remote_output(output: std::process::Output) -> (u8, Vec<u8>) {
    let code = output
        .status
        .code()
        .and_then(|code| u8::try_from(code).ok())
        .unwrap_or(1);
    let mut bytes = output.stdout;
    if code != 0 {
        bytes.extend_from_slice(&output.stderr);
    }
    (code, bytes)
}

fn run_simple_remote(state: &mut State, args: &[String]) -> Result<(u8, Vec<u8>)> {
    let Some(program) = args.first().map(String::as_str) else {
        return Ok((127, b"missing command\n".to_vec()));
    };
    if program == "si" {
        if args.get(1).map(String::as_str) == Some("--version") {
            return Ok((0, format!("{}\n", state.version).into_bytes()));
        }
        let mut command = remote_command(state, env!("CARGO_BIN_EXE_si"));
        if let Some(rest) = args.get(1..) {
            command.args(rest);
        }
        return Ok(finish_remote_output(command.output()?));
    }
    if program == "uname" {
        let mut command = remote_command(state, "uname");
        if let Some(rest) = args.get(1..) {
            command.args(rest);
        }
        return Ok(finish_remote_output(command.output()?));
    }
    if program.starts_with('/') {
        let mut command = remote_command(state, program);
        if let Some(rest) = args.get(1..) {
            command.args(rest);
        }
        return Ok(finish_remote_output(command.output()?));
    }
    Ok((127, format!("unknown command {args:?}\n").into_bytes()))
}

fn run_remote_si(
    state: &mut State,
    script: &str,
    problems: &mut Vec<String>,
) -> Result<(u8, Vec<u8>)> {
    let translated = script.replace("/home/user", &state.remote_home.to_string_lossy());
    let simple = !translated.contains('\n')
        && !translated.contains("&&")
        && !translated.contains("||")
        && !translated.contains(';')
        && !translated.contains('|');
    let args = if simple {
        shell_words(&translated)?
    } else {
        Vec::new()
    };
    let (code, bytes) = if simple {
        state.job_scripts.push(args.clone());
        run_simple_remote(state, &args)?
    } else {
        state
            .job_scripts
            .push(vec!["bash".to_owned(), "-c".to_owned(), script.to_owned()]);
        let mut command = remote_command(state, "/bin/bash");
        command.args(["-c", &translated]);
        finish_remote_output(command.output()?)
    };
    if code != 0 {
        problems.push(format!(
            "remote job failed: {}",
            String::from_utf8_lossy(&bytes)
        ));
    }
    Ok((code, bytes))
}

fn query_values(path: &str, name: &str) -> Vec<String> {
    let Some((_, query)) = path.split_once('?') else {
        return Vec::new();
    };
    url::form_urlencoded::parse(query.as_bytes())
        .filter_map(|(key, value)| (key == name).then_some(value.into_owned()))
        .collect()
}

fn remote_file_path(state: &State, url_path: &str) -> Option<PathBuf> {
    let path = url_path.split('?').next().unwrap_or(url_path);
    let decoded = percent_decode(path);
    if decoded == "/home/user" {
        return Some(state.remote_home.clone());
    }
    decoded
        .strip_prefix("/home/user/")
        .map(|rest| state.remote_home.join(rest))
}

fn percent_decode(path: &str) -> String {
    let bytes = path.as_bytes();
    let mut output = Vec::with_capacity(bytes.len());
    let mut index = 0usize;
    while index < bytes.len() {
        let Some(byte) = bytes.get(index).copied() else {
            break;
        };
        if byte == b'%'
            && let (Some(high), Some(low)) = (
                bytes
                    .get(index + 1)
                    .and_then(|byte| (*byte as char).to_digit(16)),
                bytes
                    .get(index + 2)
                    .and_then(|byte| (*byte as char).to_digit(16)),
            )
        {
            output.push(u8::try_from(high * 16 + low).unwrap_or_default());
            index += 3;
            continue;
        }
        output.push(byte);
        index += 1;
    }
    String::from_utf8_lossy(&output).into_owned()
}

fn shell_words(text: &str) -> Result<Vec<String>> {
    let mut words = Vec::new();
    let mut word = String::new();
    let mut in_single = false;
    let mut characters = text.chars().peekable();
    while let Some(character) = characters.next() {
        match character {
            '\'' => in_single = !in_single,
            '\\' if !in_single => {
                let Some(next) = characters.next() else {
                    return Err("trailing escape".into());
                };
                word.push(next);
            }
            value if value.is_whitespace() && !in_single => {
                if !word.is_empty() {
                    words.push(std::mem::take(&mut word));
                }
            }
            value => word.push(value),
        }
    }
    if in_single {
        return Err("unterminated quote".into());
    }
    if !word.is_empty() {
        words.push(word);
    }
    Ok(words)
}
