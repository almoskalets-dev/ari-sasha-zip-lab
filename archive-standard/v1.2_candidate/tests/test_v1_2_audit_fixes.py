from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from test_corrupted_packages import schemas_dir, write_valid_package
from validate_archive import ArchiveValidationError, validate_package


@pytest.mark.parametrize(
    ("bad_path", "expected_match"),
    [
        ("C:outside.txt", "Unsafe or forbidden path in integrity.files"),
        ("D:sub/file.txt", "Unsafe or forbidden path in integrity.files"),
        ("\\outside.txt", "manifest schema:"),
        ("C:\\outside.txt", "manifest schema:"),
        ("C:/outside.txt", "manifest schema:"),
    ],
)
def test_drive_and_backslash_paths_rejected(
    tmp_path: Path, schemas_dir: Path, bad_path: str, expected_match: str
) -> None:
    pkg = tmp_path / "pkg_drive_path"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"].append({"path": bad_path, "sha256": "0" * 64, "bytes": 0})
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match=expected_match):
        validate_package(pkg, schemas_dir)


@pytest.mark.parametrize("bad_name", ["bad:name.txt", "bad*name.txt", "bad?name.txt", 'bad"name.txt', "bad<name.txt", "bad>name.txt", "bad|name.txt"])
def test_windows_forbidden_chars_in_attachment_filename_rejected(
    tmp_path: Path, schemas_dir: Path, bad_name: str
) -> None:
    pkg = tmp_path / "pkg_win_chars"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()
    evt1 = json.loads(lines[0])
    evt1["attachments"][0]["filename"] = bad_name
    tpath.write_text(json.dumps(evt1) + "\n" + lines[1] + "\n", encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="attachment filename is invalid or unsafe"):
        validate_package(pkg, schemas_dir)


def test_attachments_dir_symlink_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    outside_dir = tmp_path / "outside_att_dir"
    outside_dir.mkdir()

    pkg = tmp_path / "pkg_att_dir_symlink"
    write_valid_package(pkg)
    for child in (pkg / "attachments").iterdir():
        child.unlink()
    (pkg / "attachments").rmdir()
    try:
        os.symlink(outside_dir, pkg / "attachments", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Directory symlink not permitted: {exc}")

    with pytest.raises(ArchiveValidationError, match="attachments directory must not be a symlink"):
        validate_package(pkg, schemas_dir)


def test_messages_and_tools_scope_without_tools_is_allowed_when_valid(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_tools_scope_no_calls"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["capture_scope"] = "messages_and_tools"
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    validate_package(pkg, schemas_dir)


def test_unresolved_gap_rejected_under_full_source_captured(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_unresolved_gap"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["completeness"]["gaps_detected"] = True
    manifest["completeness"]["gaps"] = [
        {
            "gap_id": "gap_001",
            "after_seq": 1,
            "before_seq": 2,
            "reason": "Missing intermediate system event",
            "verification_status": "suspected",
        }
    ]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="forbids unresolved gap status"):
        validate_package(pkg, schemas_dir)
