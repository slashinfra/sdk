//! The command tree as text: the grouped `si --help` layout and the `--cli-schema` JSON.

use crate::json::field;
use serde_json::{Value, json};
use std::io;

const SECTIONS: [(&str, &[&str]); 4] = [
    ("Start:", &["login", "create", "ls", "use"]),
    (
        "Work:",
        &["shell", "exec", "cp", "job", "agent", "port", "ssh"],
    ),
    ("Manage:", &["rm", "svm", "snapshot", "toolsets"]),
    (
        "Account:",
        &["whoami", "logout", "org", "update", "telemetry", "feedback"],
    ),
];

/// `si --help` with only global flags before it, not the help of a subcommand.
pub(super) fn requests_top_level_help(values: &[String]) -> bool {
    let mut help = false;
    let mut index = 0;
    while let Some(value) = values.get(index) {
        match value.as_str() {
            "--json" => index += 1,
            "--help" | "-h" => {
                help = true;
                index += 1;
            }
            "--project" => index += 2,
            value if value.starts_with("--project=") => index += 1,
            _ => return false,
        }
    }
    help
}

pub(super) fn print_top_level_help(command: clap::Command) -> io::Result<()> {
    let visible: Vec<&clap::Command> = command
        .get_subcommands()
        .filter(|child| !child.is_hide_set())
        .collect();
    let width = visible
        .iter()
        .map(|child| child.get_name().chars().count())
        .max()
        .unwrap_or(0);
    let mut template = String::from("{about-with-newline}\n{usage-heading} {usage}\n\n");
    for (title, names) in SECTIONS {
        template.push_str(title);
        template.push('\n');
        for name in names {
            let about = visible
                .iter()
                .find(|child| child.get_name() == *name)
                .and_then(|child| child.get_about())
                .map_or_else(String::new, ToString::to_string);
            template.push_str("  ");
            template.push_str(name);
            template.push_str(&" ".repeat(width.saturating_sub(name.chars().count())));
            template.push_str("  ");
            template.push_str(&about);
            template.push('\n');
        }
        template.push('\n');
    }
    template.push_str("Options:\n{options}");
    command.help_template(template).print_help()
}

pub(super) fn command_schema(command: &clap::Command, path: &str) -> Value {
    let usage = command.clone().render_usage().to_string();
    let usage = usage.strip_prefix("Usage: ").unwrap_or(&usage).trim();
    let arguments: Vec<_> = command
        .get_arguments()
        .filter(|argument| !argument.is_hide_set())
        .collect();
    json!({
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
    })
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
