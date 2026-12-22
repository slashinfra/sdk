"""Fail when the public Python API lost or changed something that python/api/accepted-breaks.txt does not list.

Usage: check-python-api.py REF [--update] [--source DIR]. REF is the last release; --update records the current breaks as intended.
"""

from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import griffe

ROOT = Path(__file__).resolve().parents[1]
ACCEPTED = ROOT / "python" / "api" / "accepted-breaks.txt"
HEADER = "# Intended breaks of the public API since the last release. Refresh: make api-update PKG=python\n"


def release_source(ref: str, directory: Path) -> Path:
    """The package source of ``ref``, with its generated sync client, which git does not hold."""
    archive = subprocess.run(["git", "archive", ref], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(directory, filter="data")
    generator = directory / "scripts" / "generate-python.py"
    if generator.exists():
        subprocess.run([sys.executable, str(generator)], cwd=directory, check=True)
    return directory / "python" / "src"


def load(source: Path) -> griffe.Object:
    package = griffe.load("slashinfra", search_paths=[source], resolve_aliases=True, allow_inspection=False)
    assert isinstance(package, griffe.Object)
    return package


def breaks(old: griffe.Object, new: griffe.Object) -> list[str]:
    """Every break of a public name of the package.

    Each name is compared on its own, because griffe's comparison of two packages skips a class that moved to another module.
    """
    found: set[str] = set()
    for name, member in old.members.items():
        before = target(member)
        if name.startswith("_") or before is None:
            continue
        after = target(new.members[name]) if name in new.members else None
        if after is None:
            found.add(f"{name}: {griffe.BreakageKind.OBJECT_REMOVED.value}")
            continue
        for breakage in griffe.find_breaking_changes(before, after):
            path = breakage.obj.path.removeprefix(before.path).removeprefix(after.path)
            found.add(f"{name}{path}: {breakage.kind.value}")
    return sorted(found)


def target(member: griffe.Object | griffe.Alias) -> griffe.Object | None:
    """The object that a name of the package stands for; ``None`` for an import from another package."""
    if isinstance(member, griffe.Object):
        return member
    return member.final_target if member.target_path.startswith("slashinfra.") else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--source", type=Path, default=ROOT / "python" / "src")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        found = breaks(load(release_source(options.ref, Path(directory))), load(options.source))
    if options.update:
        ACCEPTED.parent.mkdir(exist_ok=True)
        ACCEPTED.write_text(HEADER + "".join(f"{line}\n" for line in found))
        return
    accepted = set(ACCEPTED.read_text().splitlines())
    unexpected = [line for line in found if line not in accepted]
    if unexpected:
        listing = "\n".join(unexpected)
        sys.exit(f"The public Python API changed since {options.ref}:\n{listing}\nIf this is intended: make api-update PKG=python")


if __name__ == "__main__":
    main()
