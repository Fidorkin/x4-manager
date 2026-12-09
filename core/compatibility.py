"""Offline compatibility-goal lookup; planned targets are never treated as supported."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


MATRIX_FILE = Path(__file__).with_name("compatibility_matrix.json")
DEBIAN_CODENAMES = {
    "buster": "10",
    "bullseye": "11",
    "bookworm": "12",
    "trixie": "13",
}
KNOWN_RELEASES = {"10", "11", "12", "13"}
KNOWN_MODELS = {"x4-pro", "x4-plus"}
TEST_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,127}$")
UTC_TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
CORE_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key in compatibility matrix")
        result[key] = value
    return result


def load_matrix(path: Path = MATRIX_FILE) -> dict[str, Any]:
    """Load the bundled matrix. No network lookup or adapter download is performed."""
    try:
        data = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {"schema_version": None, "targets": [], "load_state": "unavailable"}
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        return {"schema_version": None, "targets": [], "load_state": "invalid"}
    targets = data.get("targets")
    if not isinstance(targets, list):
        return {"schema_version": None, "targets": [], "load_state": "invalid"}
    seen_targets = set()
    for target in targets:
        if not isinstance(target, dict):
            return {"schema_version": None, "targets": [], "load_state": "invalid"}
        model = target.get("printer_model")
        release = target.get("debian_base_release")
        status = target.get("status")
        if (not isinstance(model, str) or not model
                or str(release) not in KNOWN_RELEASES
                or not isinstance(status, str)
                or status not in {"planned", "verified", "blocked"}):
            return {"schema_version": None, "targets": [], "load_state": "invalid"}
        key = (model, str(release))
        if key in seen_targets:
            return {"schema_version": None, "targets": [], "load_state": "invalid"}
        seen_targets.add(key)
    return {"schema_version": 1, "targets": targets, "load_state": "loaded"}


def debian_base_release(os_release: dict[str, str]) -> dict[str, Optional[str]]:
    """Normalize Debian and Debian-derived releases while keeping the source visible."""
    os_id = (os_release.get("ID") or "").lower()
    id_like = (os_release.get("ID_LIKE") or "").lower().split()
    version_id = (os_release.get("VERSION_ID") or "").split(".", 1)[0]
    codename = (os_release.get("VERSION_CODENAME") or "").lower()

    release = None
    source = None
    if os_id == "debian" and version_id in KNOWN_RELEASES:
        release = version_id
        source = "VERSION_ID"
    elif codename in DEBIAN_CODENAMES and (os_id == "armbian" or "debian" in id_like):
        release = DEBIAN_CODENAMES[codename]
        source = "VERSION_CODENAME"

    return {
        "family": "debian" if release else None,
        "base_release": release,
        "source": source,
        "os_id": os_id or None,
        "os_version_id": os_release.get("VERSION_ID"),
        "os_codename": codename or None,
    }


def _valid_evidence(evidence: Any) -> bool:
    if not isinstance(evidence, list) or not evidence:
        return False
    seen_test_ids: set[str] = set()
    for item in evidence:
        if not isinstance(item, dict):
            return False
        test_id = item.get("test_id")
        tested_at = item.get("tested_at")
        core_commit = item.get("core_commit")
        if (not isinstance(test_id, str) or not TEST_ID_PATTERN.fullmatch(test_id)
                or test_id in seen_test_ids):
            return False
        if not isinstance(tested_at, str) or not UTC_TIMESTAMP_PATTERN.fullmatch(tested_at):
            return False
        try:
            datetime.strptime(tested_at, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return False
        if not isinstance(core_commit, str) or not CORE_COMMIT_PATTERN.fullmatch(core_commit):
            return False
        if item.get("result") != "passed":
            return False
        seen_test_ids.add(test_id)
    return True


def assess_target(printer_model: Optional[str],
                  os_release: dict[str, str],
                  architecture: Optional[str] = None,
                  matrix: Optional[dict[str, Any]] = None,
                  core_commit: Optional[str] = None) -> dict[str, Any]:
    """Report validation status, never infer support from a planned target."""
    normalized = debian_base_release(os_release)
    result: dict[str, Any] = {
        "status": "unknown",
        "compatibility_verified": False,
        "printer_model": printer_model,
        "architecture": architecture,
        "core_commit": core_commit,
        "linux": normalized,
        "evidence": [],
        "reason": None,
    }

    if printer_model not in KNOWN_MODELS:
        result["reason"] = "Printer model requires explicit confirmation."
        return result
    if normalized["base_release"] is None:
        result["reason"] = "The Linux release could not be normalized to a known Debian base version."
        return result

    matrix = matrix if matrix is not None else load_matrix()
    if matrix.get("load_state", "loaded") != "loaded":
        result["reason"] = "The bundled compatibility matrix could not be read."
        return result

    match = next((entry for entry in matrix.get("targets", [])
                  if isinstance(entry, dict)
                  and entry.get("printer_model") == printer_model
                  and str(entry.get("debian_base_release")) == normalized["base_release"]), None)
    if match is None:
        result["status"] = "not_in_target_plan"
        result["reason"] = "This combination is not in the current validation plan; this is not a declaration of incompatibility."
        return result

    status = match.get("status")
    evidence = match.get("evidence")
    evidence_is_valid = _valid_evidence(evidence)
    exact_environment_matches = (
        match.get("verified_os_id") == normalized["os_id"]
        and match.get("verified_os_version_id") == normalized["os_version_id"]
        and match.get("verified_architecture") == architecture
        and architecture is not None
    )
    exact_core_revision_matches = (
        isinstance(core_commit, str)
        and CORE_COMMIT_PATTERN.fullmatch(core_commit) is not None
        and isinstance(evidence, list)
        and any(item.get("core_commit") == core_commit for item in evidence if isinstance(item, dict))
    )
    if (status == "verified" and evidence_is_valid and exact_environment_matches
            and exact_core_revision_matches):
        result["status"] = "verified"
        result["compatibility_verified"] = True
        result["evidence"] = evidence
        result["reason"] = "This exact target and core revision have recorded validation evidence; other installer readiness checks remain necessary."
    elif status == "verified":
        if not evidence_is_valid or not exact_environment_matches:
            result["status"] = "invalid_verification_record"
            result["reason"] = "The verification record lacks exact OS, architecture, or test evidence."
        elif not isinstance(core_commit, str) or not CORE_COMMIT_PATTERN.fullmatch(core_commit):
            result["status"] = "core_revision_unknown"
            result["reason"] = "The current core revision is unavailable, so exact-version compatibility cannot be established."
        else:
            result["status"] = "tested_on_another_core_revision"
            result["reason"] = "The target was tested, but not with the current core revision."
    elif status == "blocked":
        result["status"] = "blocked"
        result["reason"] = match.get("note") or "This target is blocked pending review."
    elif status == "planned":
        result["status"] = "planned_not_verified"
        result["reason"] = match.get("note") or "This target has not been validated on a printer."
    else:
        result["status"] = "unknown"
        result["reason"] = "The compatibility matrix contains an unrecognized status for this target."
    result["stage"] = match.get("stage")
    return result
