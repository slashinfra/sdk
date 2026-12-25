use crate::auth::JsonBody;
use crate::{
    Result,
    client::{Connection, completion_values, encode, exit_code, query, svm_candidates, svm_rows},
    commands::quote,
    guest::{HOME, resolve_path},
    usage,
};
use clap_complete::engine::{CompletionCandidate, PathCompleter, ValueCompleter};
use flate2::{Compression, read::GzDecoder, write::GzEncoder};
use reqwest::Method;
use serde_json::Value;
use std::{
    ffi::OsStr,
    io::{self, Read},
    path::{Path, PathBuf},
};

const MAX_BYTES: u64 = 95 * 1024 * 1024;
const STDIN_NEEDS_NAME: &str = "a copy from stdin needs a file name, such as build-1:/tmp/hi.txt";

pub(super) fn run(
    source: &str,
    destination: &str,
    recursive: bool,
    gitignore: bool,
    project: Option<&str>,
) -> Result<u8> {
    let source_remote = remote(source);
    let destination_remote = remote(destination);
    let (up, svm, remote_path, local) = match (source_remote, destination_remote) {
        (None, Some((svm, path))) => (true, svm, path, source),
        (Some((svm, path)), None) => (false, svm, path, destination),
        (Some(_), Some(_)) => {
            return Err(usage(
                "copy between two SVMs is not supported; copy through this computer",
            ));
        }
        _ => {
            return Err(usage(format!(
                "one side must be an SVM path, such as build-1:{HOME}/; got \"{source}\" and \"{destination}\". In zsh write ${{SVM}}:path: $SVM:s is a zsh modifier"
            )));
        }
    };
    if recursive && local == "-" {
        return Err(usage("-r needs a local directory path"));
    }
    if gitignore && !up {
        return Err(usage(
            "--gitignore works on a copy to an SVM; the source must be a directory of this computer",
        ));
    }
    // A single upload reads its source before the SVM lookup, so a local mistake sends no request.
    let (remote_path, data) = if up && !recursive {
        if local == "-" && remote_path.ends_with('/') {
            return Err(usage(STDIN_NEEDS_NAME));
        }
        let data = read_source(local)?;
        if remote_path.ends_with('/') {
            (joined(&remote_path, local)?, data)
        } else {
            (remote_path, data)
        }
    } else {
        (remote_path, Vec::new())
    };
    let connection = Connection::svm(svm, project)?;
    if recursive {
        let mut archive = tempfile::NamedTempFile::new()?;
        let remote_archive = format!(
            "/tmp/si-{}.tgz",
            archive
                .path()
                .file_name()
                .ok_or("missing temporary filename")?
                .to_string_lossy()
        );
        if up {
            if !std::fs::metadata(local)
                .map_err(local_error(local))?
                .is_dir()
            {
                return Err(usage(
                    "source is not a directory; -r copies a directory tree",
                ));
            }
            pack(archive.as_file_mut(), Path::new(local), gitignore)?;
            upload(&connection, &remote_archive, std::fs::read(archive.path())?)?;
            // Like scp: an existing directory takes the tree under the source's name; a new path holds its contents.
            let nesting = match tree_name(local) {
                Some(name) => format!(
                    "if [ -d \"$dest\" ]; then dest=\"$dest\"/{}; fi; ",
                    quote(name)
                ),
                None => String::new(),
            };
            script(
                &connection,
                &format!(
                    "dest={}; {nesting}mkdir -p \"$dest\" && tar -xzf {} -C \"$dest\"; code=$?; rm -f {}; exit $code",
                    quote(&remote_path),
                    quote(&remote_archive),
                    quote(&remote_archive)
                ),
            )?;
        } else {
            script(
                &connection,
                &format!(
                    "tar -czf {} -C {} .",
                    quote(&remote_archive),
                    quote(&remote_path)
                ),
            )?;
            let home = source
                .split_once(':')
                .is_some_and(|(_, path)| ["", ".", "~"].contains(&path));
            let target = match tree_name(&remote_path).filter(|_| !home) {
                Some(name) if Path::new(local).is_dir() => Path::new(local).join(name),
                _ => PathBuf::from(local),
            };
            let result = (|| -> Result<()> {
                std::fs::write(
                    archive.path(),
                    download(&connection, &remote_archive, source)?,
                )?;
                std::fs::create_dir_all(&target).map_err(local_error(&target))?;
                unpack(archive.path(), &target)
            })();
            let cleanup = script(&connection, &format!("rm -f {}", quote(&remote_archive)));
            result?;
            cleanup?;
        }
    } else if up {
        match upload(&connection, &remote_path, data) {
            // Like scp: a path that names an existing directory takes the file under its own name, read again for the one retry.
            Err(error) if is_a_directory(error.as_ref()) => {
                if local == "-" {
                    return Err(usage(STDIN_NEEDS_NAME));
                }
                upload(
                    &connection,
                    &joined(&remote_path, local)?,
                    read_source(local)?,
                )?;
            }
            result => result?,
        }
    } else {
        let data = download(&connection, &remote_path, source)?;
        if local == "-" {
            use std::io::Write;
            io::stdout().lock().write_all(&data)?;
        } else {
            let path = local_destination(local, &remote_path);
            if let Some(parent) = path
                .parent()
                .filter(|parent| !parent.as_os_str().is_empty())
            {
                std::fs::create_dir_all(parent).map_err(local_error(&path))?;
            }
            std::fs::write(&path, data).map_err(local_error(&path))?;
        }
    }
    Ok(0)
}

/// Tab candidates of a `si svm cp` side: local paths and `<svm>:` before a colon; after it, the entries of a running SVM's remote directory.
pub(super) fn path_candidates(current: &OsStr) -> Vec<CompletionCandidate> {
    let word = current.to_string_lossy().into_owned();
    let Some((svm, prefix)) = word.split_once(':') else {
        let svms = svm_candidates()
            .into_iter()
            .map(|candidate| {
                CompletionCandidate::new(format!("{}:", candidate.get_value().to_string_lossy()))
                    .help(candidate.get_help().cloned())
            })
            .filter(|candidate| candidate.get_value().to_string_lossy().starts_with(&word));
        return PathCompleter::any()
            .complete(OsStr::new(&expand_home(&word)))
            .into_iter()
            .chain(svms)
            .collect();
    };
    let svm = svm.to_owned();
    let directory = prefix
        .rfind('/')
        .and_then(|end| prefix.get(..=end))
        .unwrap_or("")
        .to_owned();
    completion_values(move || remote_candidates(&svm, &directory))
        .unwrap_or_default()
        .into_iter()
        .filter(|candidate| candidate.get_value().to_string_lossy().starts_with(&word))
        .collect()
}

/// `~/x` as the local home's absolute path: a candidate that starts with `~` is escaped by zsh's `_describe`, and the completed
/// word then reaches `si` as a literal `~` that the shell no longer expands.
fn expand_home(word: &str) -> String {
    match (word.strip_prefix("~/"), std::env::home_dir()) {
        (Some(rest), Some(home)) => format!("{}/{rest}", home.display()),
        _ => word.to_owned(),
    }
}

/// The entries of `<svm>:<directory>` as full words, directories ending with `/`. Only a running SVM is asked: Tab must never wake one.
fn remote_candidates(svm: &str, directory: &str) -> Result<Vec<CompletionCandidate>> {
    let rows = svm_rows(&Connection::api(None)?, &[])?;
    let named = |row: &&Value| {
        ["id", "name"]
            .iter()
            .any(|key| row.get(key).and_then(Value::as_str) == Some(svm))
    };
    let Some(row) = rows.iter().find(named) else {
        return Ok(Vec::new());
    };
    let (Some("running"), Some(id), Some((_, remote_directory))) = (
        row.get("state").and_then(Value::as_str),
        row.get("id").and_then(Value::as_str),
        remote(&format!("{svm}:{directory}")),
    ) else {
        return Ok(Vec::new());
    };
    let connection = Connection::svm(Some(id), None)?;
    let entries: Vec<Value> = connection
        .checked_file(Method::GET, &path(&remote_directory), vec![])?
        .body_json()?;
    Ok(entries
        .iter()
        .filter_map(|entry| {
            let name = entry.get("name").and_then(Value::as_str)?;
            let slash = if entry.get("type").and_then(Value::as_str) == Some("dir") {
                "/"
            } else {
                ""
            };
            Some(CompletionCandidate::new(format!(
                "{svm}:{directory}{name}{slash}"
            )))
        })
        .collect())
}

/// A failure of a local file, printed as `error: <path>: <os text>`.
#[derive(Debug)]
pub(super) struct LocalError(String);
impl std::fmt::Display for LocalError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.0)
    }
}
impl std::error::Error for LocalError {}

/// Names `path` as the user typed it (or the joined destination) in an `io::Error`: `./missing.md: no such file or directory`.
fn local_error(path: impl AsRef<Path>) -> impl FnOnce(io::Error) -> Box<dyn std::error::Error> {
    move |error| {
        let text = error.to_string();
        let text = text
            .rfind(" (os error ")
            .filter(|_| text.ends_with(')'))
            .and_then(|end| text.get(..end))
            .unwrap_or(&text);
        let mut characters = text.chars();
        let text = match characters.next() {
            Some(first) => first.to_lowercase().chain(characters).collect(),
            None => String::new(),
        };
        Box::new(LocalError(format!("{}: {text}", path.as_ref().display())))
    }
}

/// Splits `<SVM>:<path>`; an empty SVM names the default SVM.
fn remote(value: &str) -> Option<(Option<&str>, String)> {
    let (svm, path) = value.split_once(':')?;
    if svm.contains(['/', '\\']) || svm.starts_with('~') {
        return None;
    }
    Some((
        if svm.is_empty() { None } else { Some(svm) },
        resolve_path(path, true),
    ))
}

/// The bytes of a one-file upload: standard input for `-`, else the file.
fn read_source(local: &str) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    if local == "-" {
        io::stdin().take(MAX_BYTES + 1).read_to_end(&mut data)?;
        return Ok(data);
    }
    if std::fs::metadata(local)
        .map_err(local_error(local))?
        .is_dir()
    {
        return Err(usage("local path is a directory; use -r"));
    }
    std::fs::File::open(local)
        .map_err(local_error(local))?
        .take(MAX_BYTES + 1)
        .read_to_end(&mut data)
        .map_err(local_error(local))?;
    Ok(data)
}

/// `<directory>/<the local file's name>`, with exactly one `/` between.
fn joined(directory: &str, local: &str) -> Result<String> {
    let name = Path::new(local)
        .file_name()
        .ok_or_else(|| usage("local path is a directory; use -r"))?;
    Ok(format!(
        "{}/{}",
        directory.trim_end_matches('/'),
        name.to_string_lossy()
    ))
}

/// The name a tree keeps inside an existing directory: the last component of `path`; none for `.`, `..` or the root.
fn tree_name(path: &str) -> Option<&str> {
    path.trim_end_matches('/')
        .rsplit('/')
        .next()
        .filter(|name| !["", ".", ".."].contains(name))
}

fn is_a_directory(error: &(dyn std::error::Error + 'static)) -> bool {
    has_code(error, "is_a_directory")
}

/// Whether the refusal is the catalog code `code`: a copy's own messages replace the catalog text for these.
fn has_code(error: &(dyn std::error::Error + 'static), code: &str) -> bool {
    error
        .downcast_ref::<crate::auth::ApiError>()
        .and_then(crate::auth::ApiError::code)
        == Some(code)
}

/// Where a one-file download lands: into a local directory (a path ending with `/`, `.`, or an existing directory) under the remote file's name.
fn local_destination(local: &str, remote_path: &str) -> PathBuf {
    let path = Path::new(local);
    if local.ends_with('/') || local == "." || path.is_dir() {
        path.join(remote_path.rsplit('/').next().unwrap_or(remote_path))
    } else {
        path.to_path_buf()
    }
}

fn path(value: &str) -> String {
    value.split('/').map(encode).collect::<Vec<_>>().join("/")
}
fn limit() -> Box<dyn std::error::Error> {
    "the file is larger than the 95 MiB limit; split it or use si svm exec with tar".into()
}
pub(super) fn upload(connection: &Connection, remote: &str, data: Vec<u8>) -> Result<()> {
    if data.len() as u64 > MAX_BYTES {
        return Err(limit());
    }
    let response = connection.send_file(Method::PUT, &path(remote), data)?;
    if response.status().as_u16() == 413 {
        return Err(limit());
    }
    match crate::auth::checked(response, "check the path with si svm exec") {
        Ok(_) => Ok(()),
        Err(error) if has_code(error.as_ref(), "not_found") => {
            let svm = &connection.svm;
            let parent = remote
                .rsplit_once('/')
                .map(|(parent, _)| parent)
                .filter(|parent| !parent.is_empty())
                .unwrap_or("/");
            Err(format!(
                "{svm}:{remote}: no such directory; create it with si svm exec {svm} -- mkdir -p {parent}"
            )
            .into())
        }
        Err(error) => Err(error),
    }
}
/// The bytes of a remote file; `word` is the remote side as typed, which a directory's refusal names.
pub(super) fn download(connection: &Connection, remote: &str, word: &str) -> Result<Vec<u8>> {
    let response = match connection.checked_file(Method::GET, &path(remote), vec![]) {
        Ok(response) => response,
        Err(error) if has_code(error.as_ref(), "not_found") => {
            return Err(format!("{word}: no such file").into());
        }
        Err(error) => return Err(error),
    };
    // The node serves a file with `Accept-Ranges: bytes`; a directory answers its JSON listing without it.
    let header = |name| {
        response
            .headers()
            .get(name)
            .and_then(|value| value.to_str().ok())
    };
    if header("content-type") == Some("application/json") && header("accept-ranges").is_none() {
        return Err(format!("{word} is a directory; copy it with si svm cp -r").into());
    }
    if response
        .content_length()
        .is_some_and(|length| length > MAX_BYTES)
    {
        return Err(limit());
    }
    let mut data = Vec::new();
    response.take(MAX_BYTES + 1).read_to_end(&mut data)?;
    if data.len() as u64 > MAX_BYTES {
        return Err(limit());
    }
    Ok(data)
}
pub(super) fn script(connection: &Connection, command: &str) -> Result<()> {
    let response = connection.checked(
        Method::POST,
        &format!(
            "/bin/bash?{}",
            query(&["-c".into(), command.into()], None, None, &[])
        ),
        vec![],
    )?;
    let code = exit_code(&response, true)?;
    if code != 0 {
        return Err(format!(
            "the SVM command failed with exit code {code}: {}",
            response.text()?.trim()
        )
        .into());
    }
    Ok(())
}
fn pack(destination: &mut std::fs::File, directory: &Path, gitignore: bool) -> Result<()> {
    let encoder = GzEncoder::new(destination, Compression::default());
    let mut builder = tar::Builder::new(encoder);
    builder.follow_symlinks(false);
    if gitignore {
        let walk = ignore::WalkBuilder::new(directory)
            .hidden(false)
            .ignore(false)
            .require_git(false)
            .build();
        for entry in walk {
            let entry = entry?;
            let name = entry.path().strip_prefix(directory)?;
            if !name.as_os_str().is_empty() {
                builder.append_path_with_name(entry.path(), name)?;
            }
        }
    } else {
        builder.append_dir_all(".", directory)?;
    }
    builder.into_inner()?.finish()?;
    Ok(())
}

fn unpack(archive: &Path, directory: &Path) -> Result<()> {
    let decoder = GzDecoder::new(std::fs::File::open(archive)?);
    tar::Archive::new(decoder).unpack(directory)?;
    Ok(())
}
