use crate::Result;
use std::{
    io::{self, Write},
    time::Instant,
};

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

/// The detached-shell line, after the first screen of the attach: the screen starts with the clear that would erase a line
/// written before it. It stays on the screen until the program repaints on the user's first input.
pub(super) fn notice_after(
    notice: &mut Option<String>,
    bytes: &[u8],
    first_frame: &mut Option<Instant>,
) -> Result<()> {
    if notice.is_none() {
        return Ok(());
    }
    if bytes.windows(4).any(|window| window == b"\x1b[2J") {
        if let Some(line) = notice.take() {
            let columns = match crossterm::terminal::size() {
                Ok((columns, _)) if columns > 0 => columns,
                _ => 80,
            };
            let rows = line.chars().count().div_ceil(usize::from(columns)).max(1);
            write_output(format!("\x1b7\x1b[H\x1b[{rows}L{line}\x1b8\x1b[{rows}B").as_bytes())?;
        }
    } else if first_frame.is_none() {
        *first_frame = Some(Instant::now());
    }
    Ok(())
}

pub(super) fn write_notice(notice: &mut Option<String>) -> Result<()> {
    if let Some(line) = notice.take() {
        let bytes = format!("\r\n{line}\r\n").into_bytes();
        write_output(&bytes)?;
    }
    Ok(())
}

pub(super) fn status(text: &str) -> Result<()> {
    let mut error = io::stderr().lock();
    write!(error, "\r\x1b[2K{text}")?;
    error.flush()?;
    Ok(())
}
