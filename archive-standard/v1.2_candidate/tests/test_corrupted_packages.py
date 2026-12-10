from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from validate_archive import ArchiveValidationError, validate_package


def write_valid_package(pkg_dir: Path) -> None:
    (pkg_dir / "attachments").mkdir(parents=True, exist_ok=True)
    att_path = pkg_dir / "attachments" / "note.txt"
    att_path.write_bytes(b"sample attachment\n")

    events = [
        {
            "event_id": "evt_001",
            "thread_id": "thr_test_01",
            "seq": 1,
            "ts": "2026-11-27T10:00:00Z",
            "ts_precision": "exact",
            "actor_id": "sasha",
            "event_type": "message",
            "event_provenance": {
                "source_platform": "chatgpt",
                "export_method": "official_export",
                "fidelity": "verbatim",
            },
            "content": "Первый вопрос",
            "attachments": [
                {"attachment_id": "att_001", "filename": "note.txt", "status": "saved"}
            ],
        },
        {
            "event_id": "evt_002",
            "thread_id": "thr_test_01",
            "seq": 2,
            "ts": "2026-11-27T10:01:00Z",
            "ts_precision": "exact",
            "actor_id": "ari",
            "event_type": "message",
            "event_provenance": {
                "source_platform": "chatgpt",
                "export_method": "official_export",
                "fidelity": "verbatim",
            },
            "content": "Первый ответ",
            "reply_to_seq": 1,
        },
    ]

    jsonl_bytes = ("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n").encode("utf-8")
    (pkg_dir / "transcript.jsonl").write_bytes(jsonl_bytes)

    md_bytes = b"# Thread thr_test_01\n\n- [1] sasha: \xd0\x9f\xd0\xb5\xd1\x80\xd0\xb2\xd1\x8b\xd0\xb9 \xd0\xb2\xd0\xbe\xd0\xbf\xd1\x80\xd0\xbe\xd1\x81\n"
    (pkg_dir / "transcript.md").write_bytes(md_bytes)

    def file_entry(rel: str, raw: bytes) -> dict:
        return {
            "path": rel,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        }

    manifest = {
        "schema_version": "1.1.0",
        "archive_version": 1,
        "thread_id": "thr_test_01",
        "title": "Test Thread",
        "created_at": "2026-11-27T10:00:00Z",
        "updated_at": "2026-11-27T10:01:00Z",
        "provenance": {
            "source_platform": "chatgpt",
            "export_method": "official_export",
            "source_uri": None,
        },
        "actors": [
            {"actor_id": "sasha", "display_name": "Саша", "role": "human"},
            {"actor_id": "ari", "display_name": "Ари (ChatGPT)", "role": "assistant"},
        ],
        "completeness": {
            "capture_level": "full_source_captured",
            "capture_scope": "messages_only",
            "gaps_detected": False,
            "gaps": [],
            "attachments_status": "all_saved",
        },
        "integrity": {
            "files": [
                file_entry("transcript.jsonl", jsonl_bytes),
                file_entry("transcript.md", md_bytes),
                file_entry("attachments/note.txt", att_path.read_bytes()),
            ],
            "restore_verified": False,
            "last_verified_at": None,
        },
    }
    (pkg_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.fixture
def schemas_dir(tmp_path: Path) -> Path:
    here = Path(__file__).parent
    for fname in ("manifest.v1.schema.json", "transcript-event.v1.schema.json"):
        (tmp_path / fname).write_text((here.parent / "schemas" / fname).read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def test_valid_package_passes(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_valid"
    write_valid_package(pkg)
    validate_package(pkg, schemas_dir)


def test_bad_hash_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_bad_hash"
    write_valid_package(pkg)
    (pkg / "attachments" / "note.txt").write_bytes(b"tampered content\n")
    with pytest.raises(ArchiveValidationError, match="sha256"):
        validate_package(pkg, schemas_dir)


def test_missing_attachment_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_missing_att"
    write_valid_package(pkg)
    (pkg / "attachments" / "note.txt").unlink()
    with pytest.raises(ArchiveValidationError, match="missing"):
        validate_package(pkg, schemas_dir)


def test_phantom_reply_reference_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_phantom_ref"
    write_valid_package(pkg)
    lines = (pkg / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    evt2 = json.loads(lines[1])
    evt2["reply_to_seq"] = 99
    (pkg / "transcript.jsonl").write_text(lines[0] + "\n" + json.dumps(evt2) + "\n", encoding="utf-8")
    with pytest.raises(ArchiveValidationError, match="reply_to_seq"):
        validate_package(pkg, schemas_dir)


def test_unknown_actor_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_unknown_actor"
    write_valid_package(pkg)
    lines = (pkg / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    evt2 = json.loads(lines[1])
    evt2["actor_id"] = "ghost_bot"
    (pkg / "transcript.jsonl").write_text(lines[0] + "\n" + json.dumps(evt2) + "\n", encoding="utf-8")
    with pytest.raises(ArchiveValidationError, match="ghost_bot"):
        validate_package(pkg, schemas_dir)


def test_duplicate_event_id_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_dup_eid"
    write_valid_package(pkg)
    lines = (pkg / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    evt2 = json.loads(lines[1])
    evt2["event_id"] = "evt_001"
    (pkg / "transcript.jsonl").write_text(lines[0] + "\n" + json.dumps(evt2) + "\n", encoding="utf-8")
    with pytest.raises(ArchiveValidationError, match="Duplicate event_id"):
        validate_package(pkg, schemas_dir)


def test_broken_seq_sequence_fails(tmp_path: Path, schemas_dir: Path) -> None:
    pkg = tmp_path / "pkg_broken_seq"
    write_valid_package(pkg)
    lines = (pkg / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    evt2 = json.loads(lines[1])
    evt2["seq"] = 5
    (pkg / "transcript.jsonl").write_text(lines[0] + "\n" + json.dumps(evt2) + "\n", encoding="utf-8")
    with pytest.raises(ArchiveValidationError, match="Non-contiguous seq"):
        validate_package(pkg, schemas_dir)
