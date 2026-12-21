//! The generated `si` agent skill: the command index plus the hand-written use cases, and the `si skill` commands.

use crate::{
    Result,
    commands::{SkillCommand, SkillOptions},
    environment::environment,
    json::write_json,
};
use semver::Version;
use serde_json::{Value, json};
use std::{
    fs,
    io::{self, IsTerminal, Write},
    path::{Path, PathBuf},
    process::Command,
};

#[cfg(test)]
const DESCRIPTION: &str = "Use before any si command or slashinfra task: create and reach cloud SVMs (microVMs), run commands, copy files, open ports, run coding agents, snapshot and fork. Gives every si command in one read, so you never walk --help.";

#[cfg(test)]
const INTRO: &str = "An SVM is a Linux computer in the cloud (a microVM) that comes set up for agents; it keeps its disk, sleeps when idle and wakes on the next command. `si login` signs in. Commands that take an SVM accept its name, host or id, and `[SVM]` is optional: they use the SVM set with `si svm default`, the project's only SVM, or the SVM they run inside.";

#[cfg(test)]
const USE_CASES: &str = include_str!("../skill/use-cases.md");

const SKILL: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../skills/si/SKILL.md"
));
const SDK_SKILL: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../skills/si-sdk/SKILL.md"
));
const SKILL_NAMES: [&str; 2] = ["si", "si-sdk"];
const USER_CHOICE: &str = "Your user (every project)";

struct SkillScope {
    bases: Vec<PathBuf>,
    home: Option<PathBuf>,
}

struct InstalledSkill {
    skill: String,
    version: String,
    path: PathBuf,
    display: String,
}

enum UninstallEntry {
    Removed(PathBuf),
    Skipped(PathBuf),
}

struct Frontmatter {
    name: Option<String>,
    version: Option<String>,
}

/// The skill text for one command tree and use-case body.
#[cfg(test)]
fn render(command: &clap::Command, use_cases: &str) -> String {
    let commands = crate::help::index_sections_text(command);
    format!(
        "---\nname: si\ndescription: \"{DESCRIPTION}\"\nmetadata:\n  version: {}\n---\n\n# si\n\n{INTRO}\n\n## Commands\n\n{commands}{}\n",
        env!("CARGO_PKG_VERSION"),
        use_cases.trim(),
    )
}

pub(super) fn run(command: Option<&SkillCommand>, json_output: bool) -> Result<u8> {
    match command {
        None => print_skill(),
        Some(SkillCommand::Install(options)) => install(options, json_output),
        Some(SkillCommand::Uninstall(options)) => uninstall(options, json_output),
    }
}

fn print_skill() -> Result<u8> {
    let stdout = io::stdout();
    let mut output = stdout.lock();
    output.write_all(SKILL.as_bytes())?;
    output.flush()?;
    Ok(0)
}

fn install(options: &SkillOptions, json_output: bool) -> Result<u8> {
    let Some(scope) = resolve_scope(options, json_output)? else {
        return Ok(130);
    };
    let Some(skills) = resolve_skills(options, json_output)? else {
        return Ok(130);
    };
    let version = env!("CARGO_PKG_VERSION");
    let mut installed = Vec::new();
    for skill in &skills {
        let content = skill_content(skill, version)?;
        for base in &scope.bases {
            let folder = base.join(skill);
            let file = folder.join("SKILL.md");
            if !folder.is_dir() {
                fs::create_dir_all(&folder)?;
            }
            let unchanged = match fs::read(&file) {
                Ok(existing) => existing == content.as_bytes(),
                Err(error) if error.kind() == io::ErrorKind::NotFound => false,
                Err(error) => return Err(error.into()),
            };
            if !unchanged {
                write_atomic(&folder, &file, content.as_bytes())?;
            }
            installed.push(InstalledSkill {
                skill: skill.clone(),
                version: version.to_owned(),
                path: folder.clone(),
                display: display_path(&folder, scope.home.as_deref()),
            });
        }
    }
    if json_output {
        let entries: Vec<Value> = installed
            .iter()
            .map(|item| {
                json!({
                    "skill": item.skill,
                    "version": item.version,
                    "path": item.path.display().to_string(),
                })
            })
            .collect();
        write_json(&json!({ "installed": entries }))?;
    } else {
        for item in &installed {
            println!(
                "installed {} {} → {}",
                item.skill, item.version, item.display
            );
        }
    }
    Ok(0)
}

fn uninstall(options: &SkillOptions, json_output: bool) -> Result<u8> {
    let Some(scope) = resolve_scope(options, json_output)? else {
        return Ok(130);
    };
    let Some(skills) = resolve_skills(options, json_output)? else {
        return Ok(130);
    };
    let mut entries = Vec::new();
    for skill in &skills {
        for base in &scope.bases {
            let folder = base.join(skill);
            let exists = match fs::symlink_metadata(&folder) {
                Ok(_) => true,
                Err(error) if error.kind() == io::ErrorKind::NotFound => false,
                Err(error) => return Err(error.into()),
            };
            if !exists {
                continue;
            }
            if !folder.is_dir() {
                entries.push(UninstallEntry::Skipped(folder));
                continue;
            }
            let file = folder.join("SKILL.md");
            let text = match fs::read_to_string(&file) {
                Ok(text) => text,
                Err(error) if error.kind() == io::ErrorKind::NotFound => {
                    entries.push(UninstallEntry::Skipped(folder));
                    continue;
                }
                Err(error) => return Err(error.into()),
            };
            let skill_name = parse_frontmatter(&text)
                .and_then(|frontmatter| frontmatter.name)
                .filter(|skill_name| SKILL_NAMES.contains(&skill_name.as_str()));
            if skill_name.is_some() {
                fs::remove_dir_all(&folder)?;
                entries.push(UninstallEntry::Removed(folder));
            } else {
                entries.push(UninstallEntry::Skipped(folder));
            }
        }
    }
    if json_output {
        let removed: Vec<String> = entries
            .iter()
            .filter_map(|entry| match entry {
                UninstallEntry::Removed(path) => Some(path.display().to_string()),
                UninstallEntry::Skipped(_) => None,
            })
            .collect();
        let skipped: Vec<String> = entries
            .iter()
            .filter_map(|entry| match entry {
                UninstallEntry::Skipped(path) => Some(path.display().to_string()),
                UninstallEntry::Removed(_) => None,
            })
            .collect();
        write_json(&json!({ "removed": removed, "skipped": skipped }))?;
    } else {
        for entry in &entries {
            match entry {
                UninstallEntry::Removed(path) => {
                    println!("removed {}", display_path(path, scope.home.as_deref()));
                }
                UninstallEntry::Skipped(path) => {
                    println!(
                        "skipped {}: not a slashinfra skill",
                        display_path(path, scope.home.as_deref())
                    );
                }
            }
        }
    }
    Ok(0)
}

/// Refreshes the user-scope copies of the slashinfra skills that are missing a version or carry an older one.
pub(super) fn refresh_user_skills(version: &str) -> Result<Vec<(String, String)>> {
    let target = Version::parse(version)?;
    let Some(home) = environment()?.home.clone() else {
        return Ok(Vec::new());
    };
    let mut refreshed = Vec::new();
    for base in [home.join(".claude/skills"), home.join(".agents/skills")] {
        for name in SKILL_NAMES {
            let folder = base.join(name);
            if !folder.is_dir() {
                continue;
            }
            let file = folder.join("SKILL.md");
            let text = match fs::read_to_string(&file) {
                Ok(text) => text,
                Err(error) if error.kind() == io::ErrorKind::NotFound => continue,
                Err(error) => return Err(error.into()),
            };
            let Some(frontmatter) = parse_frontmatter(&text) else {
                continue;
            };
            let Some(skill_name) = frontmatter
                .name
                .filter(|skill_name| SKILL_NAMES.contains(&skill_name.as_str()))
            else {
                continue;
            };
            let older = match frontmatter.version.as_deref() {
                None => true,
                Some(installed) => match Version::parse(installed) {
                    Ok(installed) => installed < target,
                    Err(_) => true,
                },
            };
            if !older {
                continue;
            }
            let content = skill_content(&skill_name, version)?;
            write_atomic(&folder, &file, content.as_bytes())?;
            refreshed.push((skill_name, display_path(&folder, Some(home.as_path()))));
        }
    }
    Ok(refreshed)
}

fn resolve_scope(options: &SkillOptions, json_output: bool) -> Result<Option<SkillScope>> {
    let environment = environment()?;
    let home = environment.home.clone();
    let interactive =
        !json_output && !options.yes && io::stdin().is_terminal() && io::stderr().is_terminal();
    if !options.user && !options.project_scope {
        if !interactive {
            return Err(crate::usage("give --user or --project"));
        }
        let Some(root) = git_root()? else {
            return Err(crate::usage("not in a git repository; use --user"));
        };
        let choices = vec![
            USER_CHOICE.to_owned(),
            format!("This project ({})", root.display()),
        ];
        let selected = match inquire::Select::new("Install for", choices.clone())
            .without_filtering()
            .prompt()
        {
            Ok(choice) => choice,
            Err(
                inquire::InquireError::OperationCanceled
                | inquire::InquireError::OperationInterrupted,
            ) => return Ok(None),
            Err(error) => return Err(error.into()),
        };
        if choices.first() == Some(&selected) {
            return user_scope(home).map(Some);
        }
        return Ok(Some(project_scope(&root, home)));
    }
    if options.user {
        return user_scope(home).map(Some);
    }
    let Some(root) = git_root()? else {
        return Err(crate::usage("not in a git repository; use --user"));
    };
    Ok(Some(project_scope(&root, home)))
}

fn user_scope(home: Option<PathBuf>) -> Result<SkillScope> {
    let home = home.ok_or("HOME is not set")?;
    let bases = vec![home.join(".claude/skills"), home.join(".agents/skills")];
    Ok(SkillScope {
        bases,
        home: Some(home),
    })
}

fn project_scope(root: &Path, home: Option<PathBuf>) -> SkillScope {
    SkillScope {
        bases: vec![root.join(".claude/skills"), root.join(".agents/skills")],
        home,
    }
}

fn git_root() -> Result<Option<PathBuf>> {
    let output = match Command::new("git")
        .args(["rev-parse", "--show-toplevel"])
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

fn resolve_skills(options: &SkillOptions, json_output: bool) -> Result<Option<Vec<String>>> {
    if !options.skill.is_empty() {
        return Ok(Some(unique_skill_names(&options.skill)));
    }
    let interactive =
        !json_output && !options.yes && io::stdin().is_terminal() && io::stderr().is_terminal();
    if !interactive {
        return Ok(Some(
            SKILL_NAMES.iter().map(|name| (*name).to_owned()).collect(),
        ));
    }
    let selected = match inquire::MultiSelect::new("Skills", SKILL_NAMES.to_vec())
        .with_default(&[0, 1])
        .without_filtering()
        .prompt()
    {
        Ok(selected) => selected,
        Err(
            inquire::InquireError::OperationCanceled | inquire::InquireError::OperationInterrupted,
        ) => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    Ok(Some(selected.into_iter().map(str::to_owned).collect()))
}

fn unique_skill_names(names: &[String]) -> Vec<String> {
    let mut unique = Vec::new();
    for name in names {
        if !unique.contains(name) {
            unique.push(name.clone());
        }
    }
    unique
}

fn skill_content(name: &str, version: &str) -> Result<String> {
    let text = match name {
        "si" => SKILL,
        "si-sdk" => SDK_SKILL,
        _ => return Err("unknown skill".into()),
    };
    set_metadata_version(text, version)
}

fn set_metadata_version(text: &str, version: &str) -> Result<String> {
    let body = text
        .strip_prefix("---\n")
        .ok_or("the skill has no frontmatter")?;
    let (frontmatter, rest) = body
        .split_once("\n---\n")
        .ok_or("the skill has no closing frontmatter marker")?;
    let mut lines = Vec::new();
    let mut metadata_index = None;
    let mut version_index = None;
    let mut in_metadata = false;
    for line in frontmatter.lines() {
        if in_metadata && !line.is_empty() && !line.starts_with([' ', '\t']) {
            in_metadata = false;
        }
        if line == "metadata:" {
            metadata_index = Some(lines.len());
            in_metadata = true;
        } else if in_metadata
            && version_index.is_none()
            && line.trim_start().starts_with("version:")
        {
            version_index = Some(lines.len());
        }
        lines.push(line.to_owned());
    }
    if let Some(index) = version_index {
        if let Some(line) = lines.get_mut(index) {
            *line = format!("  version: {version}");
        }
    } else if let Some(index) = metadata_index {
        lines.insert(index + 1, format!("  version: {version}"));
    } else {
        lines.push("metadata:".to_owned());
        lines.push(format!("  version: {version}"));
    }
    Ok(format!("---\n{}\n---\n{rest}", lines.join("\n")))
}

fn parse_frontmatter(text: &str) -> Option<Frontmatter> {
    let body = text.strip_prefix("---\n")?;
    let (frontmatter, _) = body.split_once("\n---\n")?;
    let mut parsed = Frontmatter {
        name: None,
        version: None,
    };
    let mut in_metadata = false;
    for line in frontmatter.lines() {
        if !line.starts_with([' ', '\t']) {
            in_metadata = line.trim_end_matches('\r') == "metadata:";
            if let Some(value) = line.strip_prefix("name:") {
                parsed.name = Some(unquote(value.trim()));
            }
        } else if in_metadata && let Some(value) = line.trim().strip_prefix("version:") {
            parsed.version = Some(unquote(value.trim()));
        }
    }
    Some(parsed)
}

fn unquote(value: &str) -> String {
    let value = value
        .strip_prefix('"')
        .and_then(|inner| inner.strip_suffix('"'))
        .or_else(|| {
            value
                .strip_prefix('\'')
                .and_then(|inner| inner.strip_suffix('\''))
        })
        .unwrap_or(value);
    value.to_owned()
}

fn write_atomic(directory: &Path, path: &Path, bytes: &[u8]) -> Result<()> {
    let mut temporary = tempfile::Builder::new()
        .prefix(".si-skill-")
        .tempfile_in(directory)?;
    temporary.write_all(bytes)?;
    temporary.as_file().sync_all()?;
    temporary.persist(path).map_err(|error| error.error)?;
    Ok(())
}

fn display_path(path: &Path, home: Option<&Path>) -> String {
    if let Some(home) = home
        && let Ok(relative) = path.strip_prefix(home)
    {
        return format!("~/{}", relative.display());
    }
    path.display().to_string()
}

#[cfg(test)]
mod tests {
    use super::{SKILL, USE_CASES, render, set_metadata_version};
    use clap::CommandFactory;
    use std::path::PathBuf;

    fn skill_path() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../skills/si/SKILL.md")
    }

    fn rendered() -> String {
        let mut command = crate::Arguments::command();
        command.build();
        render(&command, USE_CASES)
    }

    #[test]
    fn the_embedded_skill_carries_the_package_version() -> Result<(), Box<dyn std::error::Error>> {
        assert_eq!(
            set_metadata_version(SKILL, env!("CARGO_PKG_VERSION"))?,
            SKILL
        );
        Ok(())
    }

    #[test]
    #[allow(clippy::disallowed_methods)] // the golden test reads its update switch from the environment
    fn skill_file_matches_the_command_tree() -> Result<(), Box<dyn std::error::Error>> {
        let path = skill_path();
        let text = rendered();
        if std::env::var("SI_GOLDEN_UPDATE").as_deref() == Ok("1") {
            std::fs::write(&path, &text)?;
            return Ok(());
        }
        let checked_in = std::fs::read_to_string(&path)?;
        assert_eq!(
            checked_in, text,
            "skills/si/SKILL.md is stale: run SI_GOLDEN_UPDATE=1 cargo test or make skill"
        );
        Ok(())
    }

    #[test]
    fn a_new_command_changes_the_checked_in_skill() -> Result<(), Box<dyn std::error::Error>> {
        let mut command = crate::Arguments::command();
        command.build();
        let fake = command.subcommand(clap::Command::new("frobnicate").about("Do a fake thing"));
        let text = render(&fake, USE_CASES);
        let checked_in = std::fs::read_to_string(skill_path())?;
        assert_ne!(text, checked_in);
        assert!(
            text.lines()
                .any(|line| line.trim_start().starts_with("frobnicate")
                    && line.contains("Do a fake thing"))
        );
        Ok(())
    }
}
