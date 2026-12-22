"""The public API check of scripts/check-python-api.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check-python-api.py"


def write_package(source: Path, module: str, client: str) -> Path:
    package = source / "slashinfra"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(f"from .{module} import Client\n\n__all__ = ['Client']\n")
    (package / f"{module}.py").write_text(client)
    return source


def test_a_method_removed_from_a_moved_class_is_reported(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("check_python_api", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    both = "class Client:\n    def kept(self) -> None: ...\n    def gone(self) -> None: ...\n"
    one = "class Client:\n    def kept(self) -> None: ...\n"
    old = check.load(write_package(tmp_path / "old", "_client", both))
    moved = check.load(write_package(tmp_path / "moved", "_other", both))
    removed = check.load(write_package(tmp_path / "removed", "_other", one))
    assert check.breaks(old, moved) == []
    assert check.breaks(old, removed) == ["Client.gone: Public object was removed"]
