"""The constants shared by the SDK implementations, loaded from the SDK spec."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

_DIR = Path(__file__).with_name("_generated")
_SDK = cast(dict[str, Any], json.loads((_DIR / "sdk.json").read_text()))
_GUEST = cast(dict[str, Any], json.loads((_DIR / "guest-programs.json").read_text()))

API_VERSION = cast(str, _SDK["api_version"])
DEFAULT_BASE_URL = cast(str, _SDK["default_base_url"])
SVM_IDENTITY_PATH = cast(str, _SDK["svm_identity_path"])
STATUS_CODES: dict[int, str] = {int(code): name for code, name in cast(dict[str, str], _SDK["status_codes"]).items()}
CLIENT_ERRORS: dict[str, tuple[str | None, str | None, str]] = {
    code: (entry.get("fix"), entry.get("prevent"), cast(str, entry["docs"]))
    for code, entry in cast(dict[str, dict[str, str | None]], _SDK["client_errors"]).items()
}
FIX_OVERRIDES = cast(dict[str, str], _SDK["fix_overrides"])

PROGRAMS = cast(dict[str, dict[str, Any]], _GUEST["programs"])
JOB_LOG_DIR = cast(str, PROGRAMS["job"]["log_dir"])
RESPONSES = cast(dict[str, dict[str, dict[str, Any]]], _GUEST["responses"])
