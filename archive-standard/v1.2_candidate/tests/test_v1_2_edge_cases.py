from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_corrupted_packages import schemas_dir, write_valid_package
from validate_archive import ArchiveValidationError, validate_package


def test_missing_transcript_jsonl_in_integrity_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_no_jsonl_entry"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"] = [f for f in manifest["integrity"]["files"] if f["path"] != "transcript.jsonl"]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="transcript.jsonl"):
        validate_package(pkg, schemas_dir)


def test_existing_transcript_md_missing_from_integrity_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_no_md_entry"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"] = [f for f in manifest["integrity"]["files"] if f["path"] != "transcript.md"]
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="transcript.md"):
        validate_package(pkg, schemas_dir)


@pytest.mark.parametrize(
    ("bad_path", "expected_match"),
    [
        ("\\etc\\passwd", "manifest schema:"),
        ("../outside.txt", "manifest schema:"),
        ("sub/../../outside.txt", "manifest schema:"),
        ("/abs.txt", "manifest schema:"),
        ("folder/file.txt:stream", "Unsafe or forbidden path in integrity.files"),
        ("sub/CON/file.txt", "Unsafe or forbidden path in integrity.files"),
    ],
)
def test_unsafe_integrity_path_fails(
    tmp_path: Path, schemas_dir: Path, bad_path: str, expected_match: str
) -> None:
    pkg = tmp_path / "pkg_unsafe_path"
    write_valid_package(pkg)
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"].append(
        {"path": bad_path, "sha256": "0" * 64, "bytes": 0}
    )
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match=expected_match):
        validate_package(pkg, schemas_dir)


@pytest.mark.parametrize("bad_name", ["../secret.txt", "..\\secret.txt", "sub/file.txt", "..", "."])
def test_attachment_path_traversal_name_fails(tmp_path: Path, schemas_dir: Path, bad_name: str) -> None:
    pkg = tmp_path / "pkg_bad_att_name"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()
    evt1 = json.loads(lines[0])
    evt1["attachments"][0]["filename"] = bad_name
    tpath.write_text(json.dumps(evt1) + "\n" + lines[1] + "\n", encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="attachment filename is invalid or unsafe"):
        validate_package(pkg, schemas_dir)


def test_duplicate_tool_result_for_same_correlation_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_dup_tool_result"
    write_valid_package(pkg)
    tpath = pkg / "transcript.jsonl"
    lines = tpath.read_text(encoding="utf-8").splitlines()

    evt3_call = {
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
            "arguments_availability": "captured",
            "arguments": {"q": "test"},
        },
    }
    evt4_res1 = {
        "event_id": "evt_004",
        "thread_id": "thr_test_01",
        "seq": 4,
        "ts": "2026-11-27T10:02:01Z",
        "ts_precision": "exact",
        "actor_id": "ari",
        "event_type": "tool_result",
        "event_provenance": {"source_platform": "chatgpt", "export_method": "api", "fidelity": "verbatim"},
        "tool_result_meta": {
            "correlation_id": "corr_001",
            "tool_call_event_id": "evt_003",
            "tool_name": "search",
            "result_availability": "captured",
            "output": {"hits": 1},
        },
    }
    evt5_res2 = {
        "event_id": "evt_005",
        "thread_id": "thr_test_01",
        "seq": 5,
        "ts": "2026-11-27T10:02:02Z",
        "ts_precision": "exact",
        "actor_id": "ari",
        "event_type": "tool_result",
        "event_provenance": {"source_platform": "chatgpt", "export_method": "api", "fidelity": "verbatim"},
        "tool_result_meta": {
            "correlation_id": "corr_001",
            "tool_call_event_id": "evt_003",
            "tool_name": "search",
            "result_availability": "captured",
            "output": {"hits": 2},
        },
    }

    payload = "\n".join(json.dumps(x, ensure_ascii=False) for x in [json.loads(lines[0]), json.loads(lines[1]), evt3_call, evt4_res1, evt5_res2]) + "\n"
    tpath.write_text(payload, encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="duplicate tool_result"):
        validate_package(pkg, schemas_dir)
