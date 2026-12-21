//! `si setup ssh`: the SSH config block that lets ssh, scp, rsync and editors reach every SVM as `<name>.slashinfra.dev` or its address
//! (`<name>-dev.slashinfra.dev` on dev).

use crate::{
    Result,
    client::Connection,
    commands::SetupCommand,
    environment::environment,
    guest::{HOST_ZONE, SSH_USER},
    json::write_json,
};
use serde_json::json;
use std::{
    io::{self, Write},
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::Path,
};

const START: &str = "# >>> si >>>";
const END: &str = "# <<< si <<<";

pub(super) fn run(command: &SetupCommand, json_output: bool) -> Result<u8> {
    match command {
        SetupCommand::Ssh { remove } => setup(*remove, json_output),
    }
}

fn setup(remove: bool, json_output: bool) -> Result<u8> {
    let executable = std::env::current_exe()?;
    let home = environment()?.home.clone().ok_or("HOME is not set")?;
    let path = home.join(".ssh/config");
    let block = block(&executable);
    let existing = match std::fs::read_to_string(&path) {
        Ok(text) => Some(text),
        Err(error) if error.kind() == io::ErrorKind::NotFound => None,
        Err(error) => return Err(error.into()),
    };
    let (content, changed) = if remove {
        match existing.as_deref().and_then(remove_block) {
            Some(updated) if existing.as_deref() != Some(updated.as_str()) => (Some(updated), true),
            _ => (None, false),
        }
    } else {
        match existing.as_deref() {
            Some(text) if block_present(text, &block) => (None, false),
            Some(text) => (Some(replace_or_prepend(text, &block)), true),
            None => (Some(format!("{block}\n")), true),
        }
    };
    if let Some(content) = &content {
        write_config(&path, content)?;
    }
    if json_output {
        write_json(&json!({"path": path.display().to_string(), "changed": changed}))?;
    } else {
        let message = match (remove, changed) {
            (true, true) => "Removed SSH access from ~/.ssh/config.".to_owned(),
            (true, false) => "No SSH access to remove in ~/.ssh/config.".to_owned(),
            (false, true) => format!(
                "Added SSH access to ~/.ssh/config. Try: ssh <name>{}",
                Connection::api(None)?.host_suffix()?
            ),
            (false, false) => "SSH access is already set up in ~/.ssh/config.".to_owned(),
        };
        eprintln!("{message}");
    }
    Ok(0)
}

fn block(executable: &Path) -> String {
    format!(
        "{START}\nHost *.{HOST_ZONE}\n  User {SSH_USER}\n  ProxyCommand \"{}\" svm port forward --stdio %h 22\n{END}\n",
        executable.display()
    )
}

fn block_present(text: &str, block: &str) -> bool {
    marker_range(text).is_some_and(|(begin, end)| text.get(begin..end) == Some(block))
}

fn replace_or_prepend(text: &str, block: &str) -> String {
    if let Some((begin, end)) = marker_range(text) {
        let (before, rest) = text.split_at(begin);
        let (_, after) = rest.split_at(end - begin);
        format!("{before}{block}{after}")
    } else {
        format!("{block}\n{text}")
    }
}

fn remove_block(text: &str) -> Option<String> {
    let (begin, end) = marker_range(text)?;
    let (before, rest) = text.split_at(begin);
    let (_, after) = rest.split_at(end - begin);
    let after = after
        .strip_prefix("\r\n")
        .or_else(|| after.strip_prefix('\n'))
        .unwrap_or(after);
    let mut result = String::with_capacity(before.len() + after.len());
    result.push_str(before);
    result.push_str(after);
    Some(result)
}

fn marker_range(text: &str) -> Option<(usize, usize)> {
    let mut start = None;
    let mut offset = 0;
    for line in text.split_inclusive('\n') {
        let line_text = line.strip_suffix('\n').unwrap_or(line);
        let line_text = line_text.strip_suffix('\r').unwrap_or(line_text);
        if start.is_none() && line_text == START {
            start = Some(offset);
        } else if let Some(begin) = start
            && line_text == END
        {
            return Some((begin, offset + line.len()));
        }
        offset += line.len();
    }
    None
}

fn write_config(path: &Path, content: &str) -> Result<()> {
    let directory = path.parent().ok_or("SSH config path has no directory")?;
    if !directory.exists() {
        std::fs::create_dir_all(directory)?;
        std::fs::set_permissions(directory, std::fs::Permissions::from_mode(0o700))?;
    }
    if path.exists() {
        std::fs::write(path, content)?;
    } else {
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(path)?;
        file.write_all(content.as_bytes())?;
    }
    Ok(())
}
