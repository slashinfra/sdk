//! The public size rules of an SVM and the text of a memory or CPU amount.

/// The memory of `si svm create --size 2g`, in MiB: the default of a shared SVM.
pub(super) const SIZE_DEFAULT_MIB: u32 = 2048;

/// The memory of a dedicated SVM that `si svm create --compute dedicated` starts with, in MiB: the smallest dedicated size.
pub(super) const DEDICATED_SIZE_DEFAULT_MIB: u32 = 4096;

/// The memory values of a dedicated SVM, in MiB: 4, 8 and 16 GiB, one whole physical core per 4 GiB.
pub(super) const DEDICATED_SIZE_MIB: [u32; 3] = [4096, 8192, 16384];

/// The smallest memory of a database machine, in MiB: the Postgres image's `xs` base.
pub(super) const DATABASE_MEMORY_MIN_MIB: u32 = 512;

/// The largest memory of a database machine, in MiB.
pub(super) const DATABASE_MEMORY_MAX_MIB: u32 = 16384;

/// The memory step of a database machine, in MiB: every step gives a quarter CPU.
pub(super) const DATABASE_MEMORY_STEP_MIB: u32 = 512;

/// Parses `--size`: 2g, 4g, 8g or 16g as MiB.
pub(super) fn size_mib(value: &str) -> std::result::Result<u32, String> {
    match value {
        "2g" => Ok(2048),
        "4g" => Ok(4096),
        "8g" => Ok(8192),
        "16g" => Ok(16384),
        _ => Err("size is 2g, 4g, 8g or 16g".to_owned()),
    }
}

/// Parses `si org db create --size`: a whole MiB count from 512 to 16384 in steps of 512.
pub(super) fn database_memory_mib(value: &str) -> std::result::Result<u32, String> {
    let mib = value.parse::<u32>().map_err(|_| invalid_database())?;
    if !(DATABASE_MEMORY_MIN_MIB..=DATABASE_MEMORY_MAX_MIB).contains(&mib)
        || mib % DATABASE_MEMORY_STEP_MIB != 0
    {
        return Err(invalid_database());
    }
    Ok(mib)
}

/// The values of `si org db create --size` as shell completion values.
pub(super) fn database_memory_candidates() -> Vec<clap_complete::engine::CompletionCandidate> {
    (DATABASE_MEMORY_MIN_MIB..=DATABASE_MEMORY_MAX_MIB)
        .step_by(DATABASE_MEMORY_STEP_MIB as usize)
        .map(|mib| clap_complete::engine::CompletionCandidate::new(mib.to_string()))
        .collect()
}

/// True when `--compute dedicated` accepts the memory: one whole physical core per 4096 MiB.
pub(super) fn dedicated_size_mib(mib: u32) -> bool {
    DEDICATED_SIZE_MIB.contains(&mib)
}

fn invalid_database() -> String {
    format!(
        "RAM is {DATABASE_MEMORY_MIN_MIB} to {DATABASE_MEMORY_MAX_MIB} MiB in steps of {DATABASE_MEMORY_STEP_MIB}"
    )
}

/// MiB as an exact amount: whole GiB when possible, else MiB.
pub(super) fn memory_text(mib: u64) -> String {
    if mib.is_multiple_of(1024) {
        format!("{} GiB", mib / 1024)
    } else {
        format!("{mib} MiB")
    }
}

/// CPU millis as a decimal count of CPUs: `0.25 CPU`, `1 CPU`, `1.5 CPU`.
pub(super) fn cpu_text(millis: u64) -> String {
    let whole = millis / 1000;
    let fraction = millis % 1000;
    if fraction == 0 {
        format!("{whole} CPU")
    } else {
        let fraction = format!("{fraction:03}");
        format!("{whole}.{} CPU", fraction.trim_end_matches('0'))
    }
}
