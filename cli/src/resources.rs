//! The public size rules of an SVM and the text of a memory or CPU amount.

/// The memory of `si svm create --size 2g`, in MiB: the default of a shared SVM.
pub(super) const SIZE_DEFAULT_MIB: u32 = 2048;

/// The memory of a dedicated SVM that `si svm create --compute dedicated` starts with, in MiB: the smallest dedicated size.
pub(super) const DEDICATED_SIZE_DEFAULT_MIB: u32 = 4096;

/// The memory values of a dedicated SVM, in MiB: 4, 8 and 16 GiB, one whole physical core per 4 GiB.
pub(super) const DEDICATED_SIZE_MIB: [u32; 3] = [4096, 8192, 16384];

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

/// True when `--compute dedicated` accepts the memory: one whole physical core per 4096 MiB.
pub(super) fn dedicated_size_mib(mib: u32) -> bool {
    DEDICATED_SIZE_MIB.contains(&mib)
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

/// A byte count as a short size: binary units (`1.5 GiB`) or decimal units (`1.5 GB`) for upload progress.
#[expect(clippy::cast_precision_loss, reason = "a byte count reads as a size")]
pub(super) fn size_text(bytes: u64, decimal: bool) -> String {
    let size = bytes as f64;
    if decimal {
        if bytes >= 1_000_000_000 {
            format!("{:.1} GB", size / 1_000_000_000.0)
        } else if bytes >= 1_000_000 {
            format!("{:.0} MB", size / 1_000_000.0)
        } else if bytes >= 1_000 {
            format!("{:.0} KB", size / 1_000.0)
        } else {
            format!("{bytes} B")
        }
    } else {
        let units = ["B", "KiB", "MiB", "GiB", "TiB"];
        let mut size = size;
        let mut unit = 0usize;
        while size >= 1024.0 && unit < units.len().saturating_sub(1) {
            size /= 1024.0;
            unit += 1;
        }
        if unit == 0 {
            format!("{bytes} B")
        } else {
            format!("{size:.1} {}", units.get(unit).copied().unwrap_or("B"))
        }
    }
}
