from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from test_corrupted_packages import schemas_dir, write_valid_package
from validate_archive import ArchiveValidationError, validate_package


@pytest.mark.parametrize(
    ("bad_bound", "expected_match"),
    [
        (-1, "manifest schema:"),
        (0, "manifest schema:"),
        (99, "after_seq must be integer in 1.."),
        (True, "manifest schema:"),
        (False, "manifest schema:"),
    ],
)
def test_invalid_gap_bounds_and_bool_rejected(
    tmp_path: Path, schemas_dir: Path, bad_bound: object, expected_match: str
) -> None:
    pkg = tmp_path / "pkg_bad_gap_bound"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["capture_level"] = "available_captured"
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": bad_bound,
            "before_seq": 2,
            "reason": "Partial export",
            "verification_status": "confirmed",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match=expected_match):
        validate_package(pkg, schemas_dir)


def test_unavailable_attachment_under_full_source_without_gap_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_unavail_att_full"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()
    evt2 = json.loads(lines[1])
    evt2["attachments"] = [
        {"attachment_id": "att_002", "filename": "missing.bin", "status": "unavailable_in_source"}
    ]
    tpath.write_text(lines[0] + "\n" + json.dumps(evt2) + "\n", encoding="utf-8")

    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["attachments_status"] = "partial_missing"
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="unavailable_in_source attachments without a resolved attachment gap"):
        validate_package(pkg, schemas_dir)


def test_incomplete_tool_payload_with_unrelated_gap_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_tool_unrelated_gap"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()
    evt3 = {
        "event_id": "evt_003",
        "thread_id": "thr_test_01",
        "seq": 3,
        "ts": "2026-11-27T10:02:00Z",
        "ts_precision": "exact",
        "actor_id": "ari",
        "event_type": "tool_call",
        "event_provenance": {"source_platform": "chatgpt", "export_method": "api", "fidelity": "verbatim"},
        "tool_call_meta": {
            "correlation_id": "corr_001",
            "tool_name": "search",
            "parent_seq": 2,
            "arguments_availability": "unavailable",
            "arguments": None,
        },
    }
    tpath.write_text(lines[0] + "\n" + lines[1] + "\n" + json.dumps(evt3) + "\n", encoding="utf-8")

    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["capture_scope"] = "messages_and_tools"
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": 1,
            "before_seq": 2,
            "reason": "UI banner skipped",
            "verification_status": "resolved",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="incomplete tool payloads without a resolved tool gap"):
        validate_package(pkg, schemas_dir)


def test_broken_attachments_dir_symlink_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_broken_att_symlink"
    write_valid_package(pkg)
    for child in (pkg / "attachments").iterdir():
        child.unlink()
    (pkg / "attachments").rmdir()

    broken_target = tmp_path / "nonexistent_dir"
    try:
        os.symlink(broken_target, pkg / "attachments", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation not permitted: {exc}")

    with pytest.raises(ArchiveValidationError, match="attachments directory must not be a symlink"):
        validate_package(pkg, schemas_dir)


def test_attachment_file_symlink_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    real_file = tmp_path / "real_note.txt"
    payload = b"linked note\n"
    real_file.write_bytes(payload)

    pkg = tmp_path / "pkg_att_file_symlink"
    write_valid_package(pkg)
    att_file = pkg / "attachments" / "note.txt"
    att_file.unlink()
    try:
        os.symlink(real_file, att_file)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation not permitted: {exc}")

    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    for f in manifest["integrity"]["files"]:
        if f["path"] == "attachments/note.txt":
            f["sha256"] = hashlib.sha256(payload).hexdigest()
            f["bytes"] = len(payload)
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="Attachment entry must not be a symlink"):
        validate_package(pkg, schemas_dir)


@pytest.mark.parametrize("bad_name", ["CON", "NUL", "COM1", "COM1.txt", "trailing_space.txt ", "trailing_dot.txt."])
def test_windows_reserved_and_trailing_names_rejected(tmp_path: Path, schemas_dir: Path, bad_name: str) -> None:
    pkg = tmp_path / "pkg_win_reserved"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()
    evt1 = json.loads(lines[0])
    evt1["attachments"][0]["filename"] = bad_name
    tpath.write_text(json.dumps(evt1) + "\n" + lines[1] + "\n", encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="attachment filename is invalid or unsafe"):
        validate_package(pkg, schemas_dir)
