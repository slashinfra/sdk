//! The command tree as text: the command index, grouped help, and the `--cli-schema` JSON.

use crate::docs;
use crate::json::field;
use crate::outputs::{self, OutputEntry};
use serde_json::{Value, json};
use std::io::{self, Write};

const TOP_INDEX_INTRO: &str = "si: the /infra CLI. An SVM is a VM in the cloud that comes set up for agents; si creates SVMs and runs commands, files, jobs, ports, services and coding agents on them.";

/// A command that runs something: a leaf, or a group whose subcommand is optional.
pub(super) fn command_runs(command: &clap::Command) -> bool {
    command.get_subcommands().next().is_none() || !command.is_subcommand_required_set()
}

/// A pure group that only holds subcommands and requires one.
pub(super) fn is_pure_group(command: &clap::Command) -> bool {
    command.get_subcommands().next().is_some() && command.is_subcommand_required_set()
}

/// The index lines under a command, in declaration order, depth first.
fn collect_lines(command: &clap::Command, prefix: &str, lines: &mut Vec<(String, String)>) {
    for child in command.get_subcommands() {
        if child.is_hide_set() {
            continue;
        }
        let name = child.get_name();
        let path = if prefix.is_empty() {
            name.to_owned()
        } else {
            format!("{prefix} {name}")
        };
        if command_runs(child) {
            let about = child.get_about().map_or_default(ToString::to_string);
            lines.push((path.clone(), about.trim_end_matches('.').to_owned()));
        }
        if child.get_subcommands().next().is_some() {
            collect_lines(child, &path, lines);
        }
    }
}

/// The lines of the top-level index, in its three sections.
fn index_sections(command: &clap::Command) -> [(&'static str, Vec<(String, String)>); 3] {
    let mut lines = Vec::new();
    collect_lines(command, "", &mut lines);
    let svms = lines
        .iter()
        .filter(|(path, _)| path == "svm" || path.starts_with("svm "))
        .cloned()
        .collect();
    let organization = lines
        .iter()
        .filter(|(path, _)| {
            path == "org"
                || path.starts_with("org ")
                || path == "connection"
                || path.starts_with("connection ")
                || path == "profile"
                || path.starts_with("profile ")
        })
        .cloned()
        .collect();
    let account = lines
        .iter()
        .filter(|(path, _)| {
            path != "svm"
                && !path.starts_with("svm ")
                && path != "org"
                && !path.starts_with("org ")
                && path != "connection"
                && !path.starts_with("connection ")
                && path != "profile"
                && !path.starts_with("profile ")
        })
        .cloned()
        .collect();
    [
        ("SVMs:", svms),
        ("Organization:", organization),
        ("Account and CLI:", account),
    ]
}

fn formatted_lines(lines: &[(String, String)], width: usize) -> String {
    let mut output = String::new();
    for (path, about) in lines {
        let padding = width.saturating_sub(path.chars().count());
        output.push_str("  ");
        output.push_str(path);
        output.push_str(&" ".repeat(padding));
        output.push_str("  ");
        output.push_str(about);
        output.push('\n');
    }
    output
}

fn print_lines(
    output: &mut impl Write,
    lines: &[(String, String)],
    width: usize,
) -> io::Result<()> {
    output.write_all(formatted_lines(lines, width).as_bytes())
}

fn width_of(lines: &[(String, String)]) -> usize {
    lines
        .iter()
        .map(|(path, _)| path.chars().count())
        .max()
        .unwrap_or(0)
}

/// The index sections as the top-level index prints them, ending with a blank line.
pub(super) fn index_sections_text(command: &clap::Command) -> String {
    let sections = index_sections(command);
    let width = sections
        .iter()
        .flat_map(|(_, lines)| lines.iter())
        .map(|(path, _)| path.chars().count())
        .max()
        .unwrap_or(0);
    let mut output = String::new();
    for (title, lines) in &sections {
        output.push_str(title);
        output.push('\n');
        output.push_str(&formatted_lines(lines, width));
        output.push('\n');
    }
    output
}

/// Whether the words ask for the index of the root or a pure group, with only global flags and an optional help flag.
pub(super) fn index_request(
    root: &clap::Command,
    values: &[String],
) -> Option<(String, clap::Command)> {
    let mut command = root.clone();
    let mut path = Vec::new();
    let mut hidden = false;
    let mut index = 0;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            "--help" | "-h" => index += 1,
            value if value.starts_with('-') => return None,
            value => {
                let child = command
                    .get_subcommands()
                    .find(|child| {
                        child.get_name() == value
                            || child.get_all_aliases().any(|alias| alias == value)
                    })
                    .cloned()?;
                if child.is_hide_set() {
                    hidden = true;
                }
                path.push(child.get_name().to_owned());
                command = child;
                index += 1;
            }
        }
    }
    if hidden {
        return None;
    }
    let path = path.join(" ");
    if path.is_empty() || is_pure_group(&command) {
        Some((path, command))
    } else {
        None
    }
}

/// Whether any command on the path is hidden.
pub(super) fn hidden_path(root: &clap::Command, path: &str) -> bool {
    let mut command = root;
    for word in path.split_whitespace() {
        let Some(child) = command
            .get_subcommands()
            .find(|child| child.get_name() == word)
        else {
            return false;
        };
        if child.is_hide_set() {
            return true;
        }
        command = child;
    }
    false
}

/// Prints the top-level index when the path is empty, or the index of a pure group.
pub(super) fn print_index(path: &str, command: &clap::Command) -> io::Result<()> {
    let stdout = io::stdout();
    let mut output = stdout.lock();
    if path.is_empty() {
        writeln!(output, "{TOP_INDEX_INTRO}")?;
        writeln!(output)?;
        writeln!(output, "Usage: si [--json] [--project PROJECT] <command>")?;
        writeln!(output)?;
        output.write_all(index_sections_text(command).as_bytes())?;
        writeln!(
            output,
            "Each command: si <command> --help (flags, examples, JSON fields)"
        )?;
        writeln!(output, "All commands as JSON: si --cli-schema")?;
        writeln!(output, "Docs: {}", docs::cli_page(None))?;
        return Ok(());
    }
    let about = command.get_about().map_or_default(ToString::to_string);
    let mut lines = Vec::new();
    collect_lines(command, path, &mut lines);
    let width = width_of(&lines);
    let top_level = path.split_whitespace().next().unwrap_or_default();
    writeln!(output, "si {path}: {}", about.trim_end_matches('.'))?;
    writeln!(output)?;
    writeln!(output, "Usage: si {path} <command>")?;
    writeln!(output)?;
    writeln!(output, "Commands:")?;
    print_lines(&mut output, &lines, width)?;
    writeln!(output)?;
    writeln!(
        output,
        "Each command: si {path} <command> --help (flags, examples, JSON fields)"
    )?;
    writeln!(output, "Docs: {}", docs::cli_page(Some(top_level)))?;
    Ok(())
}

/// Appends the Output block to the long help of every command that prints a record.
pub(super) fn augment_output_help(command: clap::Command, path: &str) -> clap::Command {
    let mut command = if let Some(entry) = outputs::entry(path)
        && let Some(block) = output_block(entry)
    {
        let after = command.get_after_help().map(ToString::to_string);
        let combined = match after {
            Some(existing) if !existing.is_empty() => format!("{existing}\n\n{block}"),
            _ => block,
        };
        command.after_help(combined)
    } else {
        command
    };
    command = command.mut_subcommands(|child| {
        let name = child.get_name().to_owned();
        let child_path = if path.is_empty() {
            name
        } else {
            format!("{path} {name}")
        };
        augment_output_help(child, &child_path)
    });
    command
}

fn article(schema: &str) -> &'static str {
    let starts_with_vowel = schema
        .chars()
        .next()
        .is_some_and(|first| matches!(first.to_ascii_lowercase(), 'a' | 'e' | 'i' | 'o' | 'u'));
    // Svm and Ssh are read letter by letter: "an S-V-M".
    if ["Svm", "Ssh"]
        .iter()
        .any(|prefix| schema.starts_with(prefix))
        || starts_with_vowel
    {
        "an"
    } else {
        "a"
    }
}

fn wrapped_properties(properties: &[String]) -> String {
    let mut lines = Vec::new();
    let mut line = String::from("  ");
    let mut has_property = false;
    for (index, property) in properties.iter().enumerate() {
        let piece = if index + 1 < properties.len() {
            format!("{property},")
        } else {
            property.clone()
        };
        let extra = usize::from(has_property);
        if has_property && line.chars().count() + extra + piece.chars().count() > 100 {
            lines.push(line);
            line = String::from("  ");
            has_property = false;
        }
        if has_property {
            line.push(' ');
        }
        line.push_str(&piece);
        has_property = true;
    }
    if has_property || lines.is_empty() {
        lines.push(line);
    }
    lines.join("\n")
}

fn output_block(entry: &OutputEntry) -> Option<String> {
    let (list, schema) = outputs::json_schema_name(entry.json)?;
    let (article, record) = if list {
        ("a list of", "records")
    } else {
        (article(schema), "record")
    };
    let properties = wrapped_properties(&outputs::property_names(schema));
    let kebab = outputs::kebab_case(schema);
    Some(format!(
        "Output: {}. With --json: {article} {schema} {record}\n{properties}\n  schema: si schema {kebab}",
        entry.text
    ))
}

pub(super) fn command_schema(command: &clap::Command, path: &str) -> Value {
    let usage = command.clone().render_usage().to_string();
    let usage = usage.strip_prefix("Usage: ").unwrap_or(&usage).trim();
    let arguments: Vec<_> = command
        .get_arguments()
        .filter(|argument| !argument.is_hide_set())
        .collect();
    let mut schema = json!({
        "path": path,
        "about": command.get_about().map(ToString::to_string),
        "usage": usage,
        "examples": command.get_after_help().map(ToString::to_string),
        "args": arguments.iter().filter(|argument| argument.is_positional()).map(|argument| {
            let mut schema = argument_schema(argument);
            field(&mut schema, "name", json!(argument.get_id().as_str()));
            schema
        }).collect::<Vec<_>>(),
        "flags": arguments.iter().filter(|argument| !argument.is_positional()).map(|argument| {
            let mut schema = argument_schema(argument);
            let name = argument.get_long().map(|name| format!("--{name}")).or_else(|| argument.get_short().map(|name| format!("-{name}"))).unwrap_or_else(|| argument.get_id().as_str().to_owned());
            field(&mut schema, "name", json!(name));
            field(&mut schema, "short", json!(argument.get_short().map(|name| format!("-{name}"))));
            schema
        }).collect::<Vec<_>>(),
        "commands": command.get_subcommands().filter(|child| !child.is_hide_set()).map(|child| command_schema(child, format!("{path} {}", child.get_name()).trim())).collect::<Vec<_>>(),
    });
    if let Some(entry) = outputs::entry(path)
        && let Some(object) = schema.as_object_mut()
    {
        object.insert(
            "output".to_owned(),
            json!({"text": entry.text, "json": entry.json}),
        );
    }
    schema
}

fn argument_schema(argument: &clap::Arg) -> Value {
    let defaults = argument
        .get_default_values()
        .iter()
        .map(|value| value.to_string_lossy().into_owned())
        .collect::<Vec<_>>();
    let values = argument
        .get_possible_values()
        .into_iter()
        .filter(|value| !value.is_hide_set())
        .map(|value| value.get_name().to_owned())
        .collect::<Vec<_>>();
    json!({
        "value": argument.get_action().takes_values().then(|| argument.get_value_names().and_then(|names| names.first()).map_or_else(|| argument.get_id().as_str().to_owned(), ToString::to_string)),
        "help": argument.get_help().map(ToString::to_string),
        "required": argument.is_required_set(),
        "default": defaults,
        "env": argument.get_env().map(|name| name.to_string_lossy().into_owned()),
        "repeat": matches!(argument.get_action(), clap::ArgAction::Append) || argument.get_num_args().is_some_and(|range| range.max_values() > 1),
        "values": values,
    })
}
