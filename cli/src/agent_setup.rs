//! `si svm agent setup`: copy this computer's agent files to an SVM, proxy API keys through the vault and check or run the agents' logins.

use crate::{
    Result,
    auth::{self, JsonBody},
    client::{Connection, encode, svm_label, svm_rows},
    config, copy,
    environment::{Environment, environment},
    guest::HOME,
    job::{job_log, start_job, wait_job},
    json::{field, write_json},
    secrets, terminal,
    update::Progress,
    usage,
};
use flate2::{Compression, write::GzEncoder};
use reqwest::Method;
use serde_json::{Value, json};
use std::{
    fs,
    io::{self, IsTerminal, Write},
    path::{Path, PathBuf},
    process::Command,
    time::{Instant, SystemTime, UNIX_EPOCH},
};

const MAX_UPLOAD_BYTES: u64 = 95 * 1024 * 1024;
const NOT_INSTALLED_MARKER: &str = "si-agent-not-installed";
const ENTER_ALTERNATE_SCREEN: &str = "\x1b[?1049h";
const LEAVE_ALTERNATE_SCREEN: &str = "\x1b[?1049l";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Agent {
    Claude,
    Codex,
    OpenCode,
}

impl Agent {
    const ALL: [Agent; 3] = [Agent::Claude, Agent::Codex, Agent::OpenCode];

    fn id(self) -> &'static str {
        match self {
            Agent::Claude => "claude",
            Agent::Codex => "codex",
            Agent::OpenCode => "opencode",
        }
    }

    fn label(self) -> &'static str {
        match self {
            Agent::Claude => "Claude Code",
            Agent::Codex => "Codex",
            Agent::OpenCode => "OpenCode",
        }
    }

    fn doc_name(self) -> &'static str {
        match self {
            Agent::Claude => "CLAUDE.md",
            Agent::Codex | Agent::OpenCode => "AGENTS.md",
        }
    }

    fn login_command(self) -> &'static str {
        match self {
            Agent::Claude => "claude auth login",
            Agent::Codex => "codex login --device-auth",
            Agent::OpenCode => "opencode auth login",
        }
    }

    /// The arguments of the login after the agent's name: the node's agent terminal runs `/bin/<agent>` with them, while its
    /// `/bin/bash` terminal is always a plain login shell that ignores arguments.
    fn login_arguments(self) -> Vec<String> {
        self.login_command()
            .split(' ')
            .skip(1)
            .map(str::to_owned)
            .collect()
    }

    fn status_command(self) -> &'static str {
        match self {
            Agent::Claude => "claude auth status",
            Agent::Codex => "codex login status",
            Agent::OpenCode => "opencode auth list",
        }
    }

    fn folder(self, home: &Path) -> PathBuf {
        match self {
            Agent::Claude => home.join(".claude"),
            Agent::Codex => home.join(".codex"),
            Agent::OpenCode => home.join(".config/opencode"),
        }
    }

    fn uses_provider(self, provider: Provider) -> bool {
        matches!(
            (self, provider),
            (Agent::Claude, Provider::Anthropic)
                | (Agent::Codex, Provider::OpenAI)
                | (Agent::OpenCode, Provider::Anthropic | Provider::OpenAI)
        )
    }

    /// The agent of a picker option, which starts with the agent's label and two spaces.
    fn from_option(option: &str) -> Option<Self> {
        Agent::ALL
            .into_iter()
            .find(|agent| option.starts_with(&format!("{}  ", agent.label())))
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Provider {
    Anthropic,
    OpenAI,
}

impl Provider {
    const ALL: [Provider; 2] = [Provider::Anthropic, Provider::OpenAI];

    fn id(self) -> &'static str {
        match self {
            Provider::Anthropic => "anthropic",
            Provider::OpenAI => "openai",
        }
    }

    fn display(self) -> &'static str {
        match self {
            Provider::Anthropic => "Anthropic",
            Provider::OpenAI => "OpenAI",
        }
    }

    fn secret_name(self) -> &'static str {
        match self {
            Provider::Anthropic => "anthropic-api-key",
            Provider::OpenAI => "openai-api-key",
        }
    }

    fn preset(self) -> &'static str {
        match self {
            Provider::Anthropic => "anthropic",
            Provider::OpenAI => "openai",
        }
    }

    fn env_var(self) -> &'static str {
        match self {
            Provider::Anthropic => "ANTHROPIC_API_KEY",
            Provider::OpenAI => "OPENAI_API_KEY",
        }
    }
}

enum LoginState {
    SignedIn,
    Key(Vec<Provider>),
    NotSignedIn,
    NotInstalled,
    WouldSignIn,
    WouldSendKey(Vec<Provider>),
}

impl LoginState {
    fn json_name(&self) -> &'static str {
        match self {
            LoginState::SignedIn => "signed_in",
            LoginState::Key(_) | LoginState::WouldSendKey(_) => "key",
            LoginState::NotSignedIn | LoginState::WouldSignIn => "not_signed_in",
            LoginState::NotInstalled => "not_installed",
        }
    }

    fn next(&self, svm: &str, agent: Agent) -> Option<String> {
        match self {
            LoginState::NotSignedIn | LoginState::WouldSignIn => Some(format!(
                "si svm shell {svm}, then {}",
                agent.login_command()
            )),
            LoginState::SignedIn
            | LoginState::Key(_)
            | LoginState::NotInstalled
            | LoginState::WouldSendKey(_) => None,
        }
    }

    fn text(&self, svm: &str, agent: Agent) -> String {
        match self {
            LoginState::SignedIn => "signed in".into(),
            LoginState::Key(providers) => key_phrase(providers, false),
            LoginState::NotSignedIn => format!(
                "not signed in: si svm shell {svm}, then {}",
                agent.login_command()
            ),
            LoginState::NotInstalled => format!("not installed on {svm}"),
            LoginState::WouldSignIn => "would sign in".into(),
            LoginState::WouldSendKey(providers) => key_phrase(providers, true),
        }
    }
}

fn key_phrase(providers: &[Provider], would: bool) -> String {
    let names: Vec<&str> = providers
        .iter()
        .map(|provider| provider.display())
        .collect();
    if names.len() == 1 {
        let name = names.first().copied().unwrap_or("API");
        if would {
            format!("would send the {name} key through the vault")
        } else {
            format!("{name} key through the vault")
        }
    } else {
        let joined = names.join(" and ");
        if would {
            format!("would send the {joined} keys through the vault")
        } else {
            format!("{joined} keys through the vault")
        }
    }
}

struct AgentSummary {
    agent: Agent,
    skills: usize,
    files: usize,
    memory_files: usize,
    source_bytes: u64,
    doc: bool,
    rules: bool,
    memory_present: bool,
    memory_skipped: Option<&'static str>,
}

impl AgentSummary {
    fn new(agent: Agent) -> Self {
        Self {
            agent,
            skills: 0,
            files: 0,
            memory_files: 0,
            source_bytes: 0,
            doc: false,
            rules: false,
            memory_present: false,
            memory_skipped: None,
        }
    }

    fn text(&self) -> String {
        let mut parts = Vec::new();
        if self.skills > 0 {
            let noun = if self.skills == 1 { "skill" } else { "skills" };
            parts.push(format!("{} {noun}", self.skills));
        }
        if self.doc {
            parts.push(self.agent.doc_name().to_owned());
        }
        if self.rules {
            parts.push("rules".into());
        }
        if self.memory_present {
            parts.push(format!("project memory ({} files)", self.memory_files));
        }
        if let Some(reason) = self.memory_skipped {
            parts.push(format!("no project memory ({reason})"));
        }
        if parts.is_empty() {
            "nothing".into()
        } else {
            parts.join(", ")
        }
    }
}

struct AgentResult {
    summary: AgentSummary,
    login: LoginState,
}

struct TarEntry {
    local: PathBuf,
    archive: PathBuf,
}

struct Packed {
    archive: Vec<u8>,
    summaries: Vec<AgentSummary>,
    total_files: usize,
}

struct Collected {
    entries: Vec<TarEntry>,
    summaries: Vec<AgentSummary>,
}

struct MemoryPaths {
    source: PathBuf,
    archive: PathBuf,
}

fn local_home() -> Result<PathBuf> {
    environment()?
        .home
        .clone()
        .filter(|path| !path.as_os_str().is_empty())
        .ok_or_else(|| "HOME is not set".into())
}

fn selected_agents(names: &[String]) -> Vec<Agent> {
    Agent::ALL
        .iter()
        .copied()
        .filter(|agent| names.iter().any(|name| name == agent.id()))
        .collect()
}

fn agents_found(home: &Path) -> Vec<Agent> {
    Agent::ALL
        .iter()
        .copied()
        .filter(|agent| agent.folder(home).is_dir())
        .collect()
}

/// The agent picker: each option says what this computer has for that agent, so the choice is made knowing what will be copied.
fn prompt_agents(home: &Path) -> Result<Option<Vec<Agent>>> {
    let found = agents_found(home);
    let Collected { summaries, .. } = collect(home, &Agent::ALL)?;
    let keys = find_keys(home, &Agent::ALL, environment()?);
    let width = Agent::ALL
        .iter()
        .map(|agent| agent.label().chars().count())
        .max()
        .unwrap_or(0);
    let options = summaries
        .iter()
        .map(|summary| {
            let agent = summary.agent;
            let text = if found.contains(&agent) {
                providers_for(agent, &keys)
                    .iter()
                    .fold(summary.text(), |text, provider| {
                        format!("{text}, {} API key", provider.display())
                    })
            } else {
                "not on this computer".into()
            };
            format!("{:<width$}  {text}", agent.label())
        })
        .collect::<Vec<_>>();
    let defaults: Vec<usize> = found
        .iter()
        .filter_map(|agent| Agent::ALL.iter().position(|candidate| candidate == agent))
        .collect();
    match inquire::MultiSelect::new("Agents to set up", options)
        .with_default(&defaults)
        .with_validator(|selected: &[inquire::list_option::ListOption<&String>]| {
            Ok(if selected.is_empty() {
                inquire::validator::Validation::Invalid("choose at least one agent".into())
            } else {
                inquire::validator::Validation::Valid
            })
        })
        .with_formatter(&|selected| {
            selected
                .iter()
                .filter_map(|option| Agent::from_option(option.value))
                .map(Agent::label)
                .collect::<Vec<_>>()
                .join(", ")
        })
        .without_filtering()
        .prompt()
    {
        Ok(selected) => Ok(Some(
            selected
                .iter()
                .filter_map(|label| Agent::from_option(label))
                .collect(),
        )),
        Err(
            inquire::InquireError::OperationCanceled | inquire::InquireError::OperationInterrupted,
        ) => Ok(None),
        Err(error) => Err(error.into()),
    }
}

fn prompt_select(label: &str, options: Vec<String>) -> Result<Option<String>> {
    match inquire::Select::new(label, options)
        .without_filtering()
        .prompt()
    {
        Ok(choice) => Ok(Some(choice)),
        Err(
            inquire::InquireError::OperationCanceled | inquire::InquireError::OperationInterrupted,
        ) => Ok(None),
        Err(error) => Err(error.into()),
    }
}

fn prompt_confirm(question: &str) -> Result<Option<bool>> {
    match inquire::Confirm::new(question).with_default(true).prompt() {
        Ok(answer) => Ok(Some(answer)),
        Err(
            inquire::InquireError::OperationCanceled | inquire::InquireError::OperationInterrupted,
        ) => Ok(None),
        Err(error) => Err(error.into()),
    }
}

/// The project's SVM names, the default SVM first.
fn svm_choices(project: Option<&str>) -> Result<Vec<String>> {
    let rows = svm_rows(&Connection::api(project)?, &[])?;
    if rows.is_empty() {
        return Err(usage(
            "no SVMs in this project; create one with si svm create",
        ));
    }
    let default_svm = config::read_config()?.default_svm;
    let (mut defaults, others): (Vec<&Value>, Vec<&Value>) = rows.iter().partition(|row| {
        !default_svm.is_empty()
            && (row.get("id").and_then(Value::as_str) == Some(default_svm.as_str())
                || svm_label(row) == default_svm)
    });
    defaults.extend(others);
    Ok(defaults.into_iter().map(svm_label).collect())
}

fn nonempty(value: Option<String>) -> Option<String> {
    value.filter(|text| !text.trim().is_empty())
}

fn read_json_file(path: &Path) -> Option<Value> {
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

fn opencode_api_key(home: &Path, provider: &str) -> Option<String> {
    let value = read_json_file(&home.join(".local/share/opencode/auth.json"))?;
    let entry = value.get(provider)?;
    if entry.get("type").and_then(Value::as_str) != Some("api") {
        return None;
    }
    nonempty(entry.get("key").and_then(Value::as_str).map(str::to_owned))
}

fn codex_openai_key(home: &Path) -> Option<String> {
    let value = read_json_file(&home.join(".codex/auth.json"))?;
    nonempty(
        value
            .get("OPENAI_API_KEY")
            .and_then(Value::as_str)
            .map(str::to_owned),
    )
}

fn find_keys(
    home: &Path,
    selected: &[Agent],
    environment: &Environment,
) -> Vec<(Provider, String)> {
    let mut keys = Vec::new();
    for provider in Provider::ALL {
        if !selected.iter().any(|agent| agent.uses_provider(provider)) {
            continue;
        }
        let value = match provider {
            Provider::Anthropic => nonempty(environment.anthropic_api_key.clone())
                .or_else(|| opencode_api_key(home, "anthropic")),
            Provider::OpenAI => nonempty(environment.openai_api_key.clone())
                .or_else(|| codex_openai_key(home))
                .or_else(|| opencode_api_key(home, "openai")),
        };
        if let Some(value) = value {
            keys.push((provider, value));
        }
    }
    keys
}

fn providers_for(agent: Agent, keys: &[(Provider, String)]) -> Vec<Provider> {
    keys.iter()
        .map(|(provider, _)| *provider)
        .filter(|provider| agent.uses_provider(*provider))
        .collect()
}

fn consented(provider: Provider, consents: &[(Provider, bool)]) -> bool {
    consents
        .iter()
        .rev()
        .find(|(answered, _)| *answered == provider)
        .is_none_or(|(_, answer)| *answer)
}

fn pack(home: &Path, selected: &[Agent]) -> Result<Packed> {
    let Collected { entries, summaries } = collect(home, selected)?;
    let total_files = summaries
        .iter()
        .map(|summary| summary.files + summary.memory_files)
        .sum();
    let too_large = "the files are larger than the 95 MiB upload limit; remove large files from the skills folders";
    let source_bytes = summaries.iter().fold(0u64, |total, summary| {
        total.saturating_add(summary.source_bytes)
    });
    // Checked before compressing: gzip of a large home takes seconds only to be refused.
    if source_bytes > MAX_UPLOAD_BYTES {
        return Err(too_large.into());
    }
    let archive = build_archive(&entries)?;
    if archive.len() as u64 > MAX_UPLOAD_BYTES {
        return Err(too_large.into());
    }
    Ok(Packed {
        archive,
        summaries,
        total_files,
    })
}

/// The files of each selected agent and what they amount to, without reading their contents.
fn collect(home: &Path, selected: &[Agent]) -> Result<Collected> {
    let cwd = std::env::current_dir()?;
    let memory = if selected.contains(&Agent::Claude) {
        project_memory(home, &cwd)?
    } else {
        None
    };
    let mut entries = Vec::new();
    let mut summaries = Vec::new();
    for agent in selected {
        let mut summary = AgentSummary::new(*agent);
        match agent {
            Agent::Claude => {
                add_skills(
                    &home.join(".claude/skills"),
                    &PathBuf::from(".claude/skills"),
                    &mut summary,
                    &mut entries,
                )?;
                add_doc(
                    &home.join(".claude/CLAUDE.md"),
                    &PathBuf::from(".claude/CLAUDE.md"),
                    &mut summary,
                    &mut entries,
                )?;
                add_rules(
                    &home.join(".claude/rules"),
                    &PathBuf::from(".claude/rules"),
                    &mut summary,
                    &mut entries,
                )?;
                if memory.is_none() {
                    summary.memory_skipped = Some(if git_root(&cwd)?.is_none() {
                        "not in a repository"
                    } else {
                        "the repository is outside your home folder"
                    });
                }
                if let Some(memory) = &memory
                    && let Some(metadata) = metadata_if_exists(&memory.source)?
                    && metadata.is_dir()
                {
                    summary.memory_present = true;
                    collect_tree(
                        &memory.source,
                        &memory.archive,
                        true,
                        &mut summary,
                        &mut entries,
                    )?;
                }
            }
            Agent::Codex => {
                add_doc(
                    &home.join(".codex/AGENTS.md"),
                    &PathBuf::from(".codex/AGENTS.md"),
                    &mut summary,
                    &mut entries,
                )?;
                add_skills(
                    &home.join(".agents/skills"),
                    &PathBuf::from(".agents/skills"),
                    &mut summary,
                    &mut entries,
                )?;
            }
            Agent::OpenCode => {
                add_doc(
                    &home.join(".config/opencode/AGENTS.md"),
                    &PathBuf::from(".config/opencode/AGENTS.md"),
                    &mut summary,
                    &mut entries,
                )?;
                add_skills(
                    &home.join(".config/opencode/skills"),
                    &PathBuf::from(".config/opencode/skills"),
                    &mut summary,
                    &mut entries,
                )?;
            }
        }
        summaries.push(summary);
    }
    Ok(Collected { entries, summaries })
}

fn metadata_if_exists(path: &Path) -> Result<Option<fs::Metadata>> {
    match fs::metadata(path) {
        Ok(metadata) => Ok(Some(metadata)),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error.into()),
    }
}

fn add_skills(
    local: &Path,
    archive: &Path,
    summary: &mut AgentSummary,
    entries: &mut Vec<TarEntry>,
) -> Result<()> {
    let Some(metadata) = metadata_if_exists(local)? else {
        return Ok(());
    };
    if !metadata.is_dir() {
        return Ok(());
    }
    let mut children = Vec::new();
    for entry in fs::read_dir(local)? {
        children.push(entry?.path());
    }
    children.sort();
    for child in &children {
        if metadata_if_exists(child)?.is_some_and(|metadata| metadata.is_dir()) {
            summary.skills += 1;
        }
    }
    collect_tree(local, archive, false, summary, entries)
}

fn add_doc(
    local: &Path,
    archive: &Path,
    summary: &mut AgentSummary,
    entries: &mut Vec<TarEntry>,
) -> Result<()> {
    if metadata_if_exists(local)?.is_some_and(|metadata| metadata.is_file()) {
        summary.doc = true;
        collect_tree(local, archive, false, summary, entries)?;
    }
    Ok(())
}

fn add_rules(
    local: &Path,
    archive: &Path,
    summary: &mut AgentSummary,
    entries: &mut Vec<TarEntry>,
) -> Result<()> {
    if metadata_if_exists(local)?.is_some_and(|metadata| metadata.is_dir()) {
        summary.rules = true;
        collect_tree(local, archive, false, summary, entries)?;
    }
    Ok(())
}

fn collect_tree(
    local: &Path,
    archive: &Path,
    memory: bool,
    summary: &mut AgentSummary,
    entries: &mut Vec<TarEntry>,
) -> Result<()> {
    let Some(metadata) = metadata_if_exists(local)? else {
        return Ok(());
    };
    if metadata.is_dir() {
        entries.push(TarEntry {
            local: local.to_path_buf(),
            archive: archive.to_path_buf(),
        });
        let mut children = Vec::new();
        for entry in fs::read_dir(local)? {
            children.push(entry?.path());
        }
        children.sort();
        for child in children {
            let Some(name) = child.file_name() else {
                continue;
            };
            collect_tree(&child, &archive.join(name), memory, summary, entries)?;
        }
    } else if metadata.is_file() {
        entries.push(TarEntry {
            local: local.to_path_buf(),
            archive: archive.to_path_buf(),
        });
        summary.source_bytes = summary.source_bytes.saturating_add(metadata.len());
        if memory {
            summary.memory_files += 1;
        } else {
            summary.files += 1;
        }
    }
    Ok(())
}

fn project_memory(home: &Path, cwd: &Path) -> Result<Option<MemoryPaths>> {
    let Some(root) = git_root(cwd)? else {
        return Ok(None);
    };
    let canonical_home = fs::canonicalize(home)
        .map_err(|error| format!("HOME {} cannot be resolved: {error}", home.display()))?;
    let canonical_root = fs::canonicalize(&root)?;
    let Ok(relative) = canonical_root.strip_prefix(&canonical_home) else {
        return Ok(None);
    };
    if relative.as_os_str().is_empty() {
        return Ok(None);
    }
    let local_folder = claude_folder(&canonical_root.to_string_lossy());
    let relative_text = relative.to_string_lossy().replace('\\', "/");
    let target = format!("{HOME}/{relative_text}");
    let target_folder = claude_folder(&target);
    Ok(Some(MemoryPaths {
        source: home
            .join(".claude/projects")
            .join(local_folder)
            .join("memory"),
        archive: PathBuf::from(".claude/projects")
            .join(target_folder)
            .join("memory"),
    }))
}

fn git_root(cwd: &Path) -> Result<Option<PathBuf>> {
    let output = match Command::new("git")
        .args(["rev-parse", "--show-toplevel"])
        .current_dir(cwd)
        .output()
    {
        Ok(output) => output,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    if !output.status.success() {
        return Ok(None);
    }
    let text = String::from_utf8(output.stdout)?;
    let root = text.trim_end_matches(['\r', '\n']);
    if root.is_empty() {
        return Ok(None);
    }
    Ok(Some(PathBuf::from(root)))
}

fn claude_folder(path: &str) -> String {
    path.chars()
        .map(|character| {
            if character.is_ascii_alphanumeric() {
                character
            } else {
                '-'
            }
        })
        .collect()
}

fn build_archive(entries: &[TarEntry]) -> Result<Vec<u8>> {
    let encoder = GzEncoder::new(Vec::new(), Compression::default());
    let mut builder = tar::Builder::new(encoder);
    for entry in entries {
        let Some(metadata) = metadata_if_exists(&entry.local)? else {
            continue;
        };
        let mut header = tar::Header::new_gnu();
        header.set_metadata(&metadata);
        header.set_uid(0);
        header.set_gid(0);
        if metadata.is_dir() {
            header.set_entry_type(tar::EntryType::Directory);
            header.set_size(0);
            header.set_cksum();
            builder.append_data(&mut header, &entry.archive, io::empty())?;
        } else if metadata.is_file() {
            header.set_entry_type(tar::EntryType::Regular);
            header.set_size(metadata.len());
            header.set_cksum();
            let file = fs::File::open(&entry.local)?;
            builder.append_data(&mut header, &entry.archive, file)?;
        }
    }
    let encoder = builder.into_inner()?;
    Ok(encoder.finish()?)
}

#[expect(clippy::cast_precision_loss, reason = "a byte count reads as a size")]
fn size_text(bytes: u64) -> String {
    let units = ["B", "KiB", "MiB", "GiB", "TiB"];
    let mut size = bytes as f64;
    let mut unit = 0usize;
    while size >= 1024.0 && unit < units.len().saturating_sub(1) {
        size /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} B")
    } else {
        format!("{size:.1} {}", units.get(unit).copied().unwrap_or("B"))
    }
}

fn now_nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |duration| duration.as_nanos())
}

fn step<T>(progress: &Progress, label: &str, action: impl FnOnce() -> Result<T>) -> Result<T> {
    progress.show(&format!("{label}…"))?;
    match action() {
        Ok(value) => {
            progress.keep(&format!("{label}… done"))?;
            Ok(value)
        }
        Err(error) => {
            progress.keep(&format!("{label}… failed"))?;
            Err(error)
        }
    }
}

fn send_provider_key(
    api: &Connection,
    machine: &Connection,
    project: Option<&str>,
    reference: &str,
    provider: Provider,
    key_value: &str,
    selected: &[Agent],
) -> Result<()> {
    let list: Value = auth::checked(
        api.send(Method::GET, &api.scoped("/secrets"), vec![])?,
        "run si org secret ls",
    )?
    .body_json()?;
    let exists = list.as_array().is_some_and(|rows| {
        rows.iter()
            .any(|row| row.get("name").and_then(Value::as_str) == Some(provider.secret_name()))
    });
    if exists {
        let body = json!({ "value": key_value });
        let path = api.scoped(&format!("/secrets/{}", encode(provider.secret_name())));
        auth::checked(
            api.send_json(Method::PUT, &path, &body)?,
            "run si org secret ls",
        )?;
    } else {
        let mut body = json!({ "name": provider.secret_name(), "value": key_value });
        if let Some(project) = project {
            field(&mut body, "project", json!(project));
        }
        auth::checked(
            api.send_json(Method::POST, "/secrets", &body)?,
            "run si org secret ls",
        )?;
    }
    let presets = vec![format!("{}:{}", provider.preset(), provider.secret_name())];
    let settings = secrets::injection_rules(api, &presets, &[])?;
    let preset_rules = settings
        .rules
        .as_array()
        .cloned()
        .ok_or("the secret injection preset has no rules")?;
    let path = api.scoped(&format!("/svms/{}", encode(reference)));
    let machine_record: Value =
        auth::checked(api.send(Method::GET, &path, vec![])?, "run si svm ls")?.body_json()?;
    let mut rules = machine_record
        .get("secret_injections")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    for rule in preset_rules {
        if !rules.iter().any(|existing| existing == &rule) {
            rules.push(rule);
        }
    }
    let mut env = machine_record
        .get("env")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    env.insert(provider.env_var().to_owned(), json!("injected"));
    let body = json!({ "secret_injections": rules, "env": Value::Object(env) });
    auth::checked(
        api.send_json(Method::PATCH, &path, &body)?,
        &format!("run si svm get {reference}"),
    )?;
    if provider == Provider::OpenAI && selected.contains(&Agent::Codex) {
        let number = start_job(
            machine,
            "printf injected | codex login --with-api-key",
            None,
            &[],
        )?;
        let (code, _output) = wait_job(machine, number, None)?;
        if code != 0 {
            return Err(
                format!("codex login --with-api-key failed on {reference} (exit {code})").into(),
            );
        }
    }
    Ok(())
}

#[derive(Clone, Copy)]
enum LoginStatus {
    SignedIn,
    NotSignedIn,
    NotInstalled,
}

fn login_state(status: LoginStatus, proxied: &[Provider]) -> LoginState {
    match status {
        LoginStatus::NotInstalled => LoginState::NotInstalled,
        _ if !proxied.is_empty() => LoginState::Key(proxied.to_vec()),
        LoginStatus::SignedIn => LoginState::SignedIn,
        LoginStatus::NotSignedIn => LoginState::NotSignedIn,
    }
}

fn check_login(connection: &Connection, agent: Agent) -> Result<LoginStatus> {
    let script = format!(
        "command -v {} >/dev/null 2>&1 || {{ echo {NOT_INSTALLED_MARKER}; exit 127; }}\n{}",
        agent.id(),
        agent.status_command()
    );
    let number = start_job(connection, &script, None, &[])?;
    let (code, _output) = wait_job(connection, number, None)?;
    let log = job_log(connection, number)?;
    if code == 127 || log.contains(NOT_INSTALLED_MARKER) {
        return Ok(LoginStatus::NotInstalled);
    }
    let signed_in = match agent {
        Agent::Claude => code == 0 && claude_logged_in(&log),
        Agent::Codex => code == 0,
        Agent::OpenCode => code == 0 && opencode_logged_in(&log),
    };
    Ok(if signed_in {
        LoginStatus::SignedIn
    } else {
        LoginStatus::NotSignedIn
    })
}

fn claude_logged_in(output: &str) -> bool {
    if let Ok(value) = serde_json::from_str::<Value>(output.trim())
        && value.get("loggedIn").and_then(Value::as_bool) == Some(true)
    {
        return true;
    }
    output.contains("\"loggedIn\": true")
}

fn opencode_logged_in(output: &str) -> bool {
    !output.contains("No authenticated integrations")
}

fn write_result(
    svm: &str,
    results: &[AgentResult],
    skipped: &[Provider],
    bytes: u64,
    seconds: f64,
    dry_run: bool,
    json_output: bool,
) -> Result<()> {
    if json_output {
        let agents: Vec<Value> = results
            .iter()
            .map(|result| {
                json!({
                    "agent": result.summary.agent.id(),
                    "skills": result.summary.skills,
                    "files": result.summary.files,
                    "memory_files": result.summary.memory_files,
                    "login": result.login.json_name(),
                    "next": result.login.next(svm, result.summary.agent),
                })
            })
            .collect();
        write_json(&json!({
            "svm": svm,
            "agents": agents,
            "bytes": bytes,
            "seconds": seconds,
            "dry_run": dry_run,
        }))?;
    } else {
        if dry_run {
            println!("would set up on {svm}:");
        } else {
            println!("set up on {svm}:");
        }
        let width = results
            .iter()
            .map(|result| result.summary.agent.label().chars().count())
            .max()
            .unwrap_or(0);
        for result in results {
            println!(
                "  {:<width$}  {}; {}",
                result.summary.agent.label(),
                result.summary.text(),
                result.login.text(svm, result.summary.agent)
            );
        }
        if !dry_run {
            return Ok(());
        }
        let flags = results
            .iter()
            .map(|result| format!("--agent {}", result.summary.agent.id()))
            .chain(
                skipped
                    .iter()
                    .map(|provider| format!("--skip-key {}", provider.id())),
            )
            .collect::<Vec<_>>()
            .join(" ");
        println!("to run it: si svm agent setup {svm} {flags} --yes");
    }
    Ok(())
}

pub(super) fn run(
    svm: Option<&str>,
    agents: &[String],
    skip_keys: &[String],
    dry_run: bool,
    yes: bool,
    json_output: bool,
    project: Option<&str>,
) -> Result<u8> {
    let started = Instant::now();
    let interactive = io::stdin().is_terminal() && io::stderr().is_terminal();
    if !interactive && !yes && !dry_run {
        return Err(usage("add --yes to set up without questions"));
    }
    let home = local_home()?;
    let mut selected = selected_agents(agents);
    let mut svm_name = svm.map(String::from);
    let mut consents: Vec<(Provider, bool)> = Provider::ALL
        .into_iter()
        .filter(|provider| skip_keys.iter().any(|name| name == provider.id()))
        .map(|provider| (provider, false))
        .collect();
    let wizard = interactive && !yes;
    if wizard {
        if agents.is_empty() {
            match prompt_agents(&home)? {
                Some(value) => selected = value,
                None => return Ok(130),
            }
        }
        if svm_name.is_none() {
            match prompt_select("SVM", svm_choices(project)?)? {
                Some(value) => svm_name = Some(value),
                None => return Ok(130),
            }
        }
    } else if agents.is_empty() {
        selected = agents_found(&home);
        if selected.is_empty() {
            return Err(usage(
                "no coding agent found on this computer; name one with --agent",
            ));
        }
    }
    let found_keys = find_keys(&home, &selected, environment()?);
    if wizard && !dry_run {
        for (provider, _) in &found_keys {
            if consents.iter().any(|(answered, _)| answered == provider) {
                continue;
            }
            let question = format!(
                "Send your {} API key to the vault for {}? The SVM gets a placeholder, never the key.",
                provider.display(),
                svm_name.as_deref().unwrap_or("")
            );
            match prompt_confirm(&question)? {
                Some(answer) => consents.push((*provider, answer)),
                None => return Ok(130),
            }
        }
    }

    let connection = Connection::svm(svm_name.as_deref(), project)?;
    // The saved default SVM is an id; the output and the login hints name the SVM.
    let svm = match svm_name {
        Some(name) => name,
        None => connection
            .record(&connection.svm)?
            .get("name")
            .and_then(Value::as_str)
            .map_or_else(|| connection.svm.clone(), String::from),
    };
    let progress = Progress::new(!json_output && io::stderr().is_terminal());

    let packed = if dry_run {
        pack(&home, &selected)?
    } else {
        progress.show("Packing files…")?;
        match pack(&home, &selected) {
            Ok(packed) => {
                progress.keep(&format!(
                    "Packing files… done ({} files, {})",
                    packed.total_files,
                    size_text(packed.archive.len() as u64)
                ))?;
                packed
            }
            Err(error) => {
                progress.keep("Packing files… failed")?;
                return Err(error);
            }
        }
    };
    let Packed {
        archive,
        summaries,
        total_files,
    } = packed;
    let bytes = archive.len() as u64;
    let sending: Vec<(Provider, String)> = found_keys
        .iter()
        .filter(|(provider, _)| consented(*provider, &consents))
        .cloned()
        .collect();
    let skipped: Vec<Provider> = found_keys
        .iter()
        .map(|(provider, _)| *provider)
        .filter(|provider| !consented(*provider, &consents))
        .collect();

    if dry_run {
        let results: Vec<AgentResult> = summaries
            .into_iter()
            .map(|summary| {
                let providers = providers_for(summary.agent, &sending);
                let login = if providers.is_empty() {
                    LoginState::WouldSignIn
                } else {
                    LoginState::WouldSendKey(providers)
                };
                AgentResult { summary, login }
            })
            .collect();
        write_result(
            &svm,
            &results,
            &skipped,
            bytes,
            started.elapsed().as_secs_f64(),
            true,
            json_output,
        )?;
        return Ok(0);
    }

    if total_files > 0 {
        let remote_archive = format!(
            "{HOME}/.cache/si/agent-setup/{}-{}.tar.gz",
            std::process::id(),
            now_nanos()
        );
        let upload_archive = remote_archive.clone();
        step(&progress, &format!("Uploading to {svm}"), || {
            copy::script(&connection, "mkdir -p \"$HOME/.cache/si/agent-setup\"")?;
            copy::upload(&connection, &upload_archive, archive)
        })?;
        let install_archive = remote_archive.clone();
        step(&progress, "Installing", || {
            let script = format!(
                "tar -xzf \"{install_archive}\" -C \"$HOME\" && rm -f \"{install_archive}\""
            );
            let number = start_job(&connection, &script, None, &[])?;
            let (code, _output) = wait_job(&connection, number, None)?;
            if code != 0 {
                return Err(format!("the install failed with exit code {code}").into());
            }
            Ok(())
        })?;
    }

    let api = Connection::api(project)?;
    let reference = connection.svm.clone();
    let mut sent: Vec<Provider> = Vec::new();
    for (provider, key_value) in &sending {
        let label = selected
            .iter()
            .copied()
            .find(|agent| agent.uses_provider(*provider))
            .map_or(provider.display(), Agent::label);
        step(
            &progress,
            &format!("{label}: sending the API key through the vault"),
            || {
                send_provider_key(
                    &api,
                    &connection,
                    project,
                    &reference,
                    *provider,
                    key_value,
                    &selected,
                )
            },
        )?;
        sent.push(*provider);
    }

    let mut results = Vec::new();
    for summary in summaries {
        let agent = summary.agent;
        let proxied: Vec<Provider> = sent
            .iter()
            .copied()
            .filter(|provider| agent.uses_provider(*provider))
            .collect();
        let status = step(
            &progress,
            &format!("{}: checking the login", agent.label()),
            || check_login(&connection, agent),
        )?;
        let mut login = login_state(status, &proxied);
        if wizard && matches!(login, LoginState::NotSignedIn) {
            progress.keep(&format!("{}: signing in on {svm}", agent.label()))?;
            // The login runs on the alternate screen: an agent's TUI moves the cursor over lines it did not draw, and the
            // session's reset leaves the alternate screen, which restores this screen and its cursor as they were.
            write_terminal(ENTER_ALTERNATE_SCREEN)?;
            let opened = terminal::open(
                Some(&svm),
                agent.id(),
                &agent.login_arguments(),
                project,
                false,
            );
            write_terminal(LEAVE_ALTERNATE_SCREEN)?;
            opened?;
            let status = step(
                &progress,
                &format!("{}: checking the login", agent.label()),
                || check_login(&connection, agent),
            )?;
            login = login_state(status, &proxied);
        }
        results.push(AgentResult { summary, login });
    }

    write_result(
        &svm,
        &results,
        &skipped,
        bytes,
        started.elapsed().as_secs_f64(),
        false,
        json_output,
    )?;
    Ok(0)
}

fn write_terminal(sequence: &str) -> Result<()> {
    let mut stdout = io::stdout();
    if !stdout.is_terminal() {
        return Ok(());
    }
    stdout.write_all(sequence.as_bytes())?;
    stdout.flush()?;
    Ok(())
}
