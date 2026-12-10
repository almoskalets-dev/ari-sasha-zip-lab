from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_corrupted_packages import schemas_dir, write_valid_package
from validate_archive import ArchiveValidationError, validate_package


@pytest.mark.parametrize("bad_path", ["folder/C:outside.txt", "folder/file.txt:stream", "sub/CON/file.txt"])
def test_nested_windows_stream_drive_and_reserved_segment_rejected(
    tmp_path: Path, schemas_dir: Path, bad_path: str
) -> None:
    pkg = tmp_path / "pkg_nested_win_path"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"].append({"path": bad_path, "sha256": "0" * 64, "bytes": 0})
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="Unsafe or forbidden path in integrity.files"):
        validate_package(pkg, schemas_dir)


@pytest.mark.parametrize("bad_int_bound", [99])
def test_out_of_range_int_gap_bound_rejected_in_logic(
    tmp_path: Path, schemas_dir: Path, bad_int_bound: int
) -> None:
    pkg = tmp_path / "pkg_out_of_range_gap"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["capture_level"] = "available_captured"
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": bad_int_bound,
            "before_seq": 2,
            "reason": "Partial export",
            "verification_status": "confirmed",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="after_seq must be integer in 1.."):
        validate_package(pkg, schemas_dir)


def test_bool_gap_bound_rejected_by_schema(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_bool_gap"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["capture_level"] = "available_captured"
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": True,
            "before_seq": 2,
            "reason": "Partial export",
            "verification_status": "confirmed",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="manifest schema:"):
        validate_package(pkg, schemas_dir)


def test_unavailable_attachment_with_unrelated_gap_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_att_unrelated_gap"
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
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": 1,
            "before_seq": 2,
            "reason": "UI status banner omitted",
            "verification_status": "resolved",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(
        ArchiveValidationError,
        match="unavailable_in_source attachments without a resolved attachment gap",
    ):
        validate_package(pkg, schemas_dir)
