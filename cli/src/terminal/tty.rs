use crate::Result;
use std::io::{self, Write};

pub(super) struct RawTerminal;
impl Drop for RawTerminal {
    fn drop(&mut self) {
        if let Err(error) = crossterm::terminal::disable_raw_mode() {
            eprintln!("cannot restore terminal: {error}");
        }
    }
}

/// The local terminal modes that a full-screen program can leave on when its socket ends: mouse tracking, focus
/// events, bracketed paste, the kitty keyboard flags, a hidden cursor and the alternate screen. Without the reset
/// the shell that replaces the program receives mouse moves and keys as reports and prints them as text.
const MODE_RESET: &[u8] =
    b"\x1b[?1000l\x1b[?1001l\x1b[?1002l\x1b[?1003l\x1b[?1005l\x1b[?1006l\x1b[?1015l\
\x1b[?1004l\x1b[?2004l\x1b[<u\x1b[=0;1u\x1b[?25h\x1b[?1049l\x1b[?1047l\x1b[?47l";

/// Resets the local modes on every exit of [`session`], also when an error unwinds it.
pub(super) struct ResetModes;
impl Drop for ResetModes {
    fn drop(&mut self) {
        if let Err(error) = reset_modes() {
            eprintln!("cannot reset the terminal modes: {error}");
        }
    }
}

pub(super) fn reset_modes() -> Result<()> {
    write_output(MODE_RESET)
}
pub(super) fn write_output(bytes: &[u8]) -> Result<()> {
    let mut output = io::stdout().lock();
    output.write_all(bytes)?;
    output.flush()?;
    Ok(())
}

pub(super) fn status(text: &str) -> Result<()> {
    let mut error = io::stderr().lock();
    write!(error, "\r\x1b[2K{text}")?;
    error.flush()?;
    Ok(())
}
