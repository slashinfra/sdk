//! `si schema`: the schema names and the inlined JSON Schema of one record.

use crate::{Result, outputs};
use std::io::{self, Write};

pub(super) fn run(name: Option<&str>) -> Result<u8> {
    let Some(name) = name else {
        let stdout = io::stdout();
        let mut output = stdout.lock();
        for (kebab, description) in outputs::schema_list() {
            writeln!(output, "{kebab}  {description}")?;
        }
        output.flush()?;
        return Ok(0);
    };
    let Some(schema) = outputs::schema_by_name(name) else {
        return Err(crate::refusal(
            "invalid_arguments",
            format!("unknown schema {name}"),
            "si schema lists the names.",
            Some("si schema".to_owned()),
        ));
    };
    println!("{}", serde_json::to_string_pretty(&schema)?);
    Ok(0)
}
