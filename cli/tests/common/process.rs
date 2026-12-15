#![allow(dead_code)]

use crate::common::{Result, si_command};
use std::io::Read;
use std::path::Path;
use std::process::{Command, Output, Stdio};
use std::thread;

pub(crate) fn run_si(
    directory: &Path,
    base: &str,
    args: &[&str],
    envs: &[(&str, &str)],
) -> Result<Output> {
    let mut command = si_command(directory, base);
    for (name, value) in envs {
        command.env(name, value);
    }
    command.args(args);
    Ok(command.output()?)
}

pub(crate) fn run_in_pty(mut command: Command, args: &[&str]) -> Result<(i32, String, Vec<u8>)> {
    use std::os::fd::FromRawFd;
    let mut master = 0;
    let mut slave = 0;
    let result = unsafe {
        libc::openpty(
            std::ptr::addr_of_mut!(master),
            std::ptr::addr_of_mut!(slave),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
        )
    };
    if result != 0 {
        return Err("cannot allocate a pty".into());
    }
    let master_file = unsafe { std::fs::File::from_raw_fd(master) };
    let slave_file = unsafe { std::fs::File::from_raw_fd(slave) };
    let slave_in = slave_file.try_clone()?;
    let slave_err = slave_file.try_clone()?;
    command
        .args(args)
        .stdin(Stdio::from(slave_in))
        .stderr(Stdio::from(slave_err))
        .stdout(Stdio::piped());
    drop(slave_file);
    let child = command.spawn()?;
    drop(command);
    let mut reader = master_file;
    let reader_thread = thread::spawn(move || {
        let mut collected = Vec::new();
        let mut buffer = [0u8; 1024];
        loop {
            match reader.read(&mut buffer) {
                Ok(0) => break,
                Ok(count) => collected.extend_from_slice(&buffer[..count]),
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => (),
                Err(_) => break,
            }
        }
        collected
    });
    let output = child.wait_with_output()?;
    let stderr = reader_thread.join().map_err(|_| "pty reader failed")?;
    Ok((
        output.status.code().unwrap_or(-1),
        String::from_utf8_lossy(&stderr).into_owned(),
        output.stdout,
    ))
}
