//! The command tree as text: the command index, the help of a group and the exit codes.

use crate::docs;
use crate::environment::environment;
#[cfg(test)]
use crate::json::field;
use crate::outputs::{self, OutputEntry};
#[cfg(test)]
use serde_json::{Value, json};
use std::io::{self, IsTerminal, Write};

const SKILL_LINE: &str = "Agents: run `si skill` before any other command. It teaches every command, the common tasks and how to fix errors.";
const SVM_TITLE: &str = "Serverless virtual machines (SVM)";

/// Every exit code with its meaning: `si help exit-codes` and the table of the agent skill.
const EXIT_CODES: [(u8, &str); 8] = [
    (0, "Success"),
    (1, "Failure not covered by another code"),
    (2, "Usage error: bad arguments, or no SVM to choose"),
    (
        3,
        "Not signed in, login denied or expired, or the key lacks access",
    ),
    (4, "Not found"),
    (5, "Plan limit"),
    (
        75,
        "Login pending, busy, or connection lost: hand both login links to the user and rerun `si login`, or retry",
    ),
    (124, "Timeout"),
];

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

type Section = (String, Vec<(String, String)>);

/// The lines of every command, in the three sections of the agent skill.
#[cfg(test)]
fn index_sections(command: &clap::Command) -> [Section; 3] {
    let mut lines = Vec::new();
    collect_lines(command, "", &mut lines);
    let [mut svms, mut organization, mut account] = [Vec::new(), Vec::new(), Vec::new()];
    for line in lines {
        match line.0.split(' ').next() {
            Some("svm") => svms.push(line),
            Some("org" | "connection" | "profile") => organization.push(line),
            _ => account.push(line),
        }
    }
    [
        (SVM_TITLE.to_owned(), svms),
        ("Organization".to_owned(), organization),
        ("Account and CLI".to_owned(), account),
    ]
}

/// The direct children of a command, one line each: a group is one line with its own description.
fn child_lines(command: &clap::Command, prefix: &str, groups: bool) -> Vec<(String, String)> {
    command
        .get_subcommands()
        .filter(|child| !child.is_hide_set())
        .filter(|child| child.get_subcommands().next().is_some() == groups)
        .map(|child| {
            let about = child.get_about().map_or_default(ToString::to_string);
            (
                format!("{prefix}{}", child.get_name()),
                about.trim_end_matches('.').to_owned(),
            )
        })
        .collect()
}

/// The sections of `si`: the commands and groups of an SVM, then the groups and commands beside it.
fn top_sections(command: &clap::Command) -> Vec<Section> {
    let svm = command.find_subcommand("svm");
    let svm_lines = |groups| svm.map_or_default(|svm| child_lines(svm, "svm ", groups));
    let (organization, account): (Vec<_>, Vec<_>) = [false, true]
        .into_iter()
        .flat_map(|groups| child_lines(command, "", groups))
        .filter(|(name, _)| name != "svm" && name != "help")
        .partition(|(name, _)| ["org", "connection", "profile"].contains(&name.as_str()));
    vec![
        (SVM_TITLE.to_owned(), svm_lines(false)),
        ("Inside an SVM".to_owned(), svm_lines(true)),
        ("Organization".to_owned(), organization),
        ("Account and CLI".to_owned(), account),
        (
            "Help topics".to_owned(),
            vec![(
                "help exit-codes".to_owned(),
                "The exit codes of si and what each one means".to_owned(),
            )],
        ),
    ]
}

/// The sections of a group: its own commands, then one section per group below it.
fn group_sections(command: &clap::Command, path: &str) -> Vec<Section> {
    let mut sections = vec![(
        "Commands".to_owned(),
        child_lines(command, &format!("{path} "), false),
    )];
    for child in command
        .get_subcommands()
        .filter(|child| !child.is_hide_set() && child.get_subcommands().next().is_some())
    {
        let child_path = format!("{path} {}", child.get_name());
        let mut lines = Vec::new();
        if command_runs(child) {
            let about = child.get_about().map_or_default(ToString::to_string);
            lines.push((child_path.clone(), about.trim_end_matches('.').to_owned()));
        }
        collect_lines(child, &child_path, &mut lines);
        sections.push((format!("{} commands", child.get_name()), lines));
    }
    sections.retain(|(_, lines)| !lines.is_empty());
    sections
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

fn width_of(sections: &[Section]) -> usize {
    sections
        .iter()
        .flat_map(|(_, lines)| lines)
        .map(|(path, _)| path.chars().count())
        .max()
        .unwrap_or(0)
}

/// Every command in its section, as the agent skill lists them, ending with a blank line.
#[cfg(test)]
pub(super) fn index_sections_text(command: &clap::Command) -> String {
    let sections = index_sections(command);
    let width = width_of(&sections);
    let mut output = String::new();
    for (title, lines) in &sections {
        output.push_str(title);
        output.push_str(":\n");
        output.push_str(&formatted_lines(lines, width));
        output.push('\n');
    }
    output
}

/// A section heading: capitals, and bold on a terminal unless `NO_COLOR` is set.
fn heading(title: &str) -> String {
    let title = title.to_uppercase();
    let plain = environment().map_or(true, |environment| environment.no_color);
    if plain || !io::stdout().is_terminal() {
        title
    } else {
        format!("\x1b[1m{title}\x1b[0m")
    }
}

fn write_sections(output: &mut impl Write, sections: &[Section]) -> io::Result<()> {
    let width = width_of(sections);
    for (title, lines) in sections {
        write!(
            output,
            "{}\n{}\n",
            heading(title),
            formatted_lines(lines, width)
        )?;
    }
    Ok(())
}

pub(super) fn print_exit_codes() -> io::Result<()> {
    let mut output = io::stdout().lock();
    writeln!(output, "The exit codes of si.\n\n{}", heading("Exit codes"))?;
    for (code, meaning) in EXIT_CODES {
        writeln!(output, "  {code:<3}  {}", meaning.replace('`', ""))?;
    }
    writeln!(
        output,
        "\nsi svm exec and si svm job wait exit with the code of the program they ran."
    )
}

/// The exit codes as the Markdown rows of the agent skill.
#[cfg(test)]
pub(super) fn exit_code_rows() -> String {
    EXIT_CODES
        .iter()
        .map(|(code, meaning)| format!("| {code} | {meaning} |"))
        .collect::<Vec<_>>()
        .join("\n")
        + "\n"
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

/// Prints the sections of `si` when the path is empty, or those of a pure group.
pub(super) fn print_index(path: &str, command: &clap::Command) -> io::Result<()> {
    let mut output = io::stdout().lock();
    let usage = heading("Usage");
    let more = heading("Learn more");
    if path.is_empty() {
        writeln!(output, "si is the command line of /infra.\n{SKILL_LINE}\n")?;
        writeln!(output, "{usage}\n  si <command> <subcommand> [flags]\n")?;
        write_sections(&mut output, &top_sections(command))?;
        writeln!(
            output,
            "{}\n  --json               Print the result as JSON\n  --project <PROJECT>  The project of the command: an id or a name\n  --version            Print the version\n",
            heading("Flags")
        )?;
        writeln!(
            output,
            "{}\n  $ si svm create --name web\n  $ si svm exec web -- uname -a\n  $ si svm cp -r --gitignore ./app web:/home/user/app\n",
            heading("Examples")
        )?;
        writeln!(
            output,
            "{more}\n  si svm                 Every command of SVMs\n  si <command> --help    The flags, examples and JSON fields of a command\n  {}",
            docs::cli_page(None)
        )?;
        return Ok(());
    }
    let about = command.get_about().map_or_default(ToString::to_string);
    let top_level = path.split_whitespace().next().unwrap_or_default();
    writeln!(output, "{}\n", about.trim_end_matches('.'))?;
    writeln!(output, "{usage}\n  si {path} <command> [flags]\n")?;
    write_sections(&mut output, &group_sections(command, path))?;
    writeln!(
        output,
        "{more}\n  si {path} <command> --help    The flags, examples and JSON fields of a command\n  {}",
        docs::cli_page(Some(top_level))
    )
}

/// Appends the example of `outputs.toml` to the help of a command that shows none.
fn with_example(command: clap::Command, path: &str) -> clap::Command {
    let after = command.get_after_help().map_or_default(ToString::to_string);
    let Some(entry) = outputs::entry(path).filter(|_| !after.contains("Examples:")) else {
        return command;
    };
    let gap = if after.is_empty() { "" } else { "\n\n" };
    command.after_help(format!("{after}{gap}Examples:\n  {}", entry.example))
}

/// Appends the Output block to the long help of every command that prints a record.
pub(super) fn augment_output_help(command: clap::Command, path: &str) -> clap::Command {
    let command = with_example(command, path);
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

/// The command tree that `tests/runtime/command-surface.json` records: the website builds the CLI reference from it.
#[cfg(test)]
pub(super) fn command_schema(command: &clap::Command, path: &str) -> Value {
    let command = &with_example(command.clone(), path);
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

#[cfg(test)]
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
