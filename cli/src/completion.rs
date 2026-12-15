//! Dynamic shell completion: `clap_complete`'s registration, with zsh's leading `~` kept expandable.
//!
//! `PathCompleter` answers a typed `~/x` with the same `~/` prefix. zsh's `_describe` escapes a candidate that
//! starts with `~`, so the completed word reaches `si` as a literal `~` and the shell no longer expands it,
//! while bash inserts the same candidate unquoted and the expansion still happens. `copy::path_candidates`
//! therefore answers a `~/x` with the absolute home path, and zsh's registration inserts that answer with
//! `compadd -U`, which has no prefix to match and does not quote a `~` it does not see.

use clap::{Command, CommandFactory};
use clap_complete::env::{Bash, Elvish, EnvCompleter, Fish, Powershell, Shells, Zsh};
use std::{
    ffi::OsString,
    io::{self, Write},
    path::Path,
};

/// Run the completion request of `COMPLETE` when the shell set it, else return to `main`.
pub(super) fn complete() {
    let shells: [&dyn EnvCompleter; 5] = [&Bash, &Elvish, &Fish, &Powershell, &ZshHome];
    clap_complete::CompleteEnv::with_factory(crate::Arguments::command)
        .shells(Shells(&shells))
        .complete();
}

/// zsh, with a registration that completes a `~/` path as the absolute home path.
struct ZshHome;

impl EnvCompleter for ZshHome {
    fn name(&self) -> &'static str {
        "zsh"
    }

    fn is(&self, name: &str) -> bool {
        name == "zsh"
    }

    fn write_registration(
        &self,
        var: &str,
        name: &str,
        bin: &str,
        completer: &str,
        buf: &mut dyn Write,
    ) -> io::Result<()> {
        let mut stock = Vec::new();
        Zsh.write_registration(var, name, bin, completer, &mut stock)?;
        let function = format!("_clap_dynamic_completer_{}", name.replace('-', "_"));
        let stock = String::from_utf8_lossy(&stock).replacen(
            &format!("function {function}()"),
            &format!("function {function}_stock()"),
            1,
        );
        buf.write_all(stock.as_bytes())?;
        let wrapper = WRAPPER
            .replace("FUNCTION", &function)
            .replace("VARIABLE", var)
            .replace("COMPLETER", &quote(completer));
        buf.write_all(wrapper.as_bytes())
    }

    fn write_complete(
        &self,
        command: &mut Command,
        arguments: Vec<OsString>,
        current_dir: Option<&Path>,
        buf: &mut dyn Write,
    ) -> io::Result<()> {
        Zsh.write_complete(command, arguments, current_dir, buf)
    }
}

/// The zsh wrapper around `clap_complete`'s function: a word that starts with `~/` goes through the binary and
/// lands with `compadd -U`; every other word keeps the stock path.
const WRAPPER: &str = r#"function FUNCTION() {
    local current="${words[CURRENT]}"
    if [[ "$current" == '~/'* ]]; then
        local _CLAP_COMPLETE_INDEX=$(expr $CURRENT - 1)
        local _CLAP_IFS=$'\n'
        local completions=("${(@f)$( \
            _CLAP_IFS="$_CLAP_IFS" \
            _CLAP_COMPLETE_INDEX="$_CLAP_COMPLETE_INDEX" \
            VARIABLE="zsh" \
            COMPLETER -- "${words[@]}" 2>/dev/null \
        )}")
        local -a dirs=()
        local -a other=()
        local completion
        for completion in "${completions[@]}"; do
            local value="${completion%%:*}"
            if [[ "$value" == */ ]]; then
                dirs+=("${value%/}")
            else
                other+=("$completion")
            fi
        done
        [[ -n $dirs ]] && compadd -U -S '/' -r '/' -- "${dirs[@]}"
        [[ -n $other ]] && compadd -U -- "${other[@]}"
        return
    fi
    FUNCTION_stock "$@"
}
"#;

/// `value` as one zsh word: a single-quoted string, with an embedded `'` closed, escaped and reopened.
fn quote(value: &str) -> String {
    format!("'{}'", value.replace('\'', "'\\''"))
}
