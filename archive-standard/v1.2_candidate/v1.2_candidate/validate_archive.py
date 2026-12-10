from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
DRIVE_COLON_RE = re.compile(r"^[A-Za-z]:")
FORBIDDEN_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED_STEM_RE = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE)
TOOL_GAP_KEYWORDS = ("tool", "payload", "arguments", "output", "инструмент", "аргумент", "результат")
ATTACHMENT_GAP_KEYWORDS = ("attachment", "file", "audio", "video", "вложен", "файл", "аудио", "видео")


class ArchiveValidationError(Exception):
    """Raised when an archive thread package fails schema, integrity, or logic checks."""


def is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def sha256_file(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def normalize_rel_path(rel: str) -> str:
    return rel.replace("\\", "/")


def is_strict_filename(name: str) -> bool:
    if not name or name in (".", ".."):
        return False
    if name != name.rstrip(" ."):
        return False
    if FORBIDDEN_FILENAME_CHARS_RE.search(name) is not None:
        return False
    stem = name.split(".", 1)[0]
    if WINDOWS_RESERVED_STEM_RE.match(stem) is not None:
        return False
    return True


def is_safe_relative_path(rel: str) -> bool:
    if not rel or rel.startswith(("/", "\\")) or DRIVE_COLON_RE.match(rel):
        return False
    parts = re.split(r"[/\\]", rel)
    if any(not is_strict_filename(part) for part in parts):
        return False
    if parts[-1] == "manifest.json":
        return False
    return True


def _has_documented_gap(gaps: list[dict[str, Any]], keywords: tuple[str, ...]) -> bool:
    for g in gaps:
        if g.get("verification_status") != "resolved":
            continue
        reason_lower = str(g.get("reason", "")).lower()
        if any(kw in reason_lower for kw in keywords):
            return True
    return False


def validate_package(package_dir: Path, schemas_dir: Path) -> list[str]:
    errors: list[str] = []
    manifest_path = package_dir / "manifest.json"
    transcript_path = package_dir / "transcript.jsonl"

    if manifest_path.is_symlink():
        raise ArchiveValidationError("manifest.json must not be a symlink")
    if transcript_path.is_symlink():
        raise ArchiveValidationError("transcript.jsonl must not be a symlink")
    if not manifest_path.is_file():
        raise ArchiveValidationError("Missing manifest.json")
    if not transcript_path.is_file():
        raise ArchiveValidationError("Missing transcript.jsonl")

    manifest_schema = json.loads((schemas_dir / "manifest.v1.schema.json").read_text(encoding="utf-8"))
    event_schema = json.loads((schemas_dir / "transcript-event.v1.schema.json").read_text(encoding="utf-8"))

    format_checker = FormatChecker()
    manifest_validator = Draft202012Validator(manifest_schema, format_checker=format_checker)
    event_validator = Draft202012Validator(event_schema, format_checker=format_checker)

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ArchiveValidationError(f"Invalid JSON in manifest.json: {exc}") from exc

    for err in manifest_validator.iter_errors(manifest):
        errors.append(f"manifest schema: {err.message} at {'/'.join(str(p) for p in err.path)}")

    events: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(transcript_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw_line.strip():
            errors.append(f"transcript.jsonl line {line_no}: empty line is forbidden")
            continue
        try:
            evt = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            errors.append(f"transcript.jsonl line {line_no}: invalid JSON ({exc})")
            continue
        for err in event_validator.iter_errors(evt):
            errors.append(f"event line {line_no}: {err.message} at {'/'.join(str(p) for p in err.path)}")
        events.append(evt)

    if errors:
        raise ArchiveValidationError("\n".join(errors))

    thread_id = manifest["thread_id"]
    actors = manifest["actors"]
    actor_ids = [a["actor_id"] for a in actors]
    if len(actor_ids) != len(set(actor_ids)):
        errors.append("Duplicate actor_id in manifest.actors")
    actor_set = set(actor_ids)

    completeness = manifest["completeness"]
    gaps = completeness["gaps"]
    gap_ids = [g["gap_id"] for g in gaps]
    if len(gap_ids) != len(set(gap_ids)):
        errors.append("Duplicate gap_id in completeness.gaps")

    if completeness["gaps_detected"] and len(gaps) == 0:
        errors.append("gaps_detected is true but completeness.gaps is empty")
    if not completeness["gaps_detected"] and len(gaps) > 0:
        errors.append("gaps_detected is false but completeness.gaps is non-empty")

    capture_level = completeness["capture_level"]
    capture_scope = completeness["capture_scope"]
    max_seq = len(events)

    for gap in gaps:
        gid = gap["gap_id"]
        after_s = gap["after_seq"]
        before_s = gap["before_seq"]

        if after_s is not None:
            if not is_strict_int(after_s) or after_s < 1 or after_s > max_seq:
                errors.append(f"gap {gid}: after_seq must be integer in 1..{max_seq}, got {after_s!r}")
        if before_s is not None:
            if not is_strict_int(before_s) or before_s < 1 or before_s > max_seq:
                errors.append(f"gap {gid}: before_seq must be integer in 1..{max_seq}, got {before_s!r}")
        if is_strict_int(after_s) and is_strict_int(before_s) and after_s >= before_s:
            errors.append(f"gap {gid}: after_seq {after_s} must be less than before_seq {before_s}")
        if capture_level == "full_source_captured" and gap["verification_status"] != "resolved":
            errors.append(
                f"gap {gid}: capture_level 'full_source_captured' forbids unresolved gap status '{gap['verification_status']}'"
            )

    seen_event_ids: set[str] = set()
    seen_attachment_ids: set[str] = set()
    seen_attachment_filenames: set[str] = set()
    seen_correlations: dict[str, dict[str, Any]] = {}
    seen_result_correlations: set[str] = set()
    events_by_seq: dict[int, dict[str, Any]] = {}
    saved_attachments_by_relpath: dict[str, str] = {}
    unavailable_attachments_count = 0
    total_event_attachments = 0
    tool_events_count = 0
    incomplete_tool_payload_count = 0

    expected_seq = 1
    for evt in events:
        seq = evt["seq"]
        if not is_strict_int(seq) or seq != expected_seq:
            errors.append(f"Non-contiguous seq: expected {expected_seq}, got {seq!r}")
        expected_seq += 1

        if evt["thread_id"] != thread_id:
            errors.append(f"seq {seq}: thread_id {evt['thread_id']} != manifest thread_id {thread_id}")

        eid = evt["event_id"]
        if eid in seen_event_ids:
            errors.append(f"Duplicate event_id: {eid}")
        seen_event_ids.add(eid)

        if evt["actor_id"] not in actor_set:
            errors.append(f"seq {seq}: unknown actor_id '{evt['actor_id']}'")

        if evt["ts"] is None and evt["ts_precision"] != "unknown":
            errors.append(f"seq {seq}: ts is null but ts_precision is '{evt['ts_precision']}'")

        reply_to = evt.get("reply_to_seq")
        if reply_to is not None and (not is_strict_int(reply_to) or reply_to >= seq or reply_to not in events_by_seq):
            errors.append(f"seq {seq}: invalid reply_to_seq {reply_to!r}")

        etype = evt["event_type"]
        if etype == "correction":
            cmeta = evt["correction_meta"]
            tseq = cmeta["target_seq"]
            target = events_by_seq.get(tseq) if is_strict_int(tseq) else None
            if target is None or tseq >= seq:
                errors.append(f"seq {seq}: correction target_seq {tseq!r} invalid or not earlier")
            elif target["event_id"] != cmeta["target_event_id"]:
                errors.append(
                    f"seq {seq}: target_event_id {cmeta['target_event_id']} != event at seq {tseq} ({target['event_id']})"
                )

        elif etype == "tool_call":
            tool_events_count += 1
            tmeta = evt["tool_call_meta"]
            if tmeta["arguments_availability"] in ("summary_only", "unavailable"):
                incomplete_tool_payload_count += 1
            pseq = tmeta["parent_seq"]
            if not is_strict_int(pseq) or pseq >= seq or pseq not in events_by_seq:
                errors.append(f"seq {seq}: tool_call parent_seq {pseq!r} invalid or not earlier")
            cid = tmeta["correlation_id"]
            if cid in seen_correlations:
                errors.append(f"seq {seq}: duplicate correlation_id {cid}")
            seen_correlations[cid] = evt

        elif etype == "tool_result":
            tool_events_count += 1
            rmeta = evt["tool_result_meta"]
            if rmeta["result_availability"] in ("summary_only", "unavailable"):
                incomplete_tool_payload_count += 1
            cid = rmeta["correlation_id"]
            if cid in seen_result_correlations:
                errors.append(f"seq {seq}: duplicate tool_result for correlation_id {cid}")
            seen_result_correlations.add(cid)

            call_evt = seen_correlations.get(cid)
            if call_evt is None:
                errors.append(f"seq {seq}: tool_result correlation_id {cid} has no matching tool_call")
            else:
                cmeta = call_evt["tool_call_meta"]
                if call_evt["seq"] >= seq:
                    errors.append(f"seq {seq}: tool_result precedes tool_call {call_evt['seq']}")
                if rmeta["tool_call_event_id"] != call_evt["event_id"]:
                    errors.append(f"seq {seq}: tool_call_event_id mismatch for {cid}")
                if rmeta["tool_name"] != cmeta["tool_name"]:
                    errors.append(f"seq {seq}: tool_name mismatch for {cid}")

        for att in evt.get("attachments", []):
            total_event_attachments += 1
            aid = att["attachment_id"]
            fname = att["filename"]
            if aid in seen_attachment_ids:
                errors.append(f"Duplicate attachment_id: {aid}")
            seen_attachment_ids.add(aid)

            if not is_strict_filename(fname):
                errors.append(f"seq {seq}: attachment filename is invalid or unsafe, got '{fname}'")
                continue

            if fname in seen_attachment_filenames:
                errors.append(f"seq {seq}: duplicate attachment filename '{fname}'")
            seen_attachment_filenames.add(fname)

            if att["status"] == "saved":
                rel = f"attachments/{fname}"
                saved_attachments_by_relpath[rel] = aid
            elif att["status"] == "unavailable_in_source":
                unavailable_attachments_count += 1

        events_by_seq[seq] = evt

    if capture_scope == "messages_only" and tool_events_count > 0:
        errors.append("capture_scope is 'messages_only' but tool events exist in transcript")

    if (
        capture_level == "full_source_captured"
        and capture_scope != "messages_only"
        and incomplete_tool_payload_count > 0
        and not (completeness["gaps_detected"] and _has_documented_gap(gaps, TOOL_GAP_KEYWORDS))
    ):
        errors.append(
            "capture_level is 'full_source_captured' with incomplete tool payloads without a resolved tool gap"
        )

    if (
        capture_level == "full_source_captured"
        and unavailable_attachments_count > 0
        and not (completeness["gaps_detected"] and _has_documented_gap(gaps, ATTACHMENT_GAP_KEYWORDS))
    ):
        errors.append(
            "capture_level is 'full_source_captured' with unavailable_in_source attachments without a resolved attachment gap"
        )

    att_status = completeness["attachments_status"]
    attachments_dir = package_dir / "attachments"
    disk_attachment_rels: set[str] = set()

    if attachments_dir.is_symlink():
        errors.append("attachments directory must not be a symlink")
    elif attachments_dir.is_dir():
        for entry in attachments_dir.iterdir():
            if entry.is_symlink():
                errors.append(f"Attachment entry must not be a symlink: attachments/{entry.name}")
            elif entry.is_file():
                disk_attachment_rels.add(f"attachments/{entry.name}")

    if att_status == "none":
        if total_event_attachments > 0 or len(disk_attachment_rels) > 0:
            errors.append("attachments_status is 'none' but attachments exist in events or disk")
    elif att_status == "all_saved" and unavailable_attachments_count > 0:
        errors.append("attachments_status is 'all_saved' but some attachments are unavailable_in_source")

    manifest_files = manifest["integrity"]["files"]
    manifest_file_map: dict[str, dict[str, Any]] = {}
    pkg_resolved = package_dir.resolve()

    for finfo in manifest_files:
        raw_rel = finfo["path"]
        if not is_safe_relative_path(raw_rel):
            errors.append(f"Unsafe or forbidden path in integrity.files: {raw_rel}")
            continue
        rel = normalize_rel_path(raw_rel)
        if rel in manifest_file_map:
            errors.append(f"Duplicate path in integrity.files: {rel}")
            continue
        manifest_file_map[rel] = finfo

        candidate_path = package_dir / rel
        if candidate_path.is_symlink():
            errors.append(f"Listed file must not be a symlink: {rel}")
            continue

        target_path = candidate_path.resolve()
        if not target_path.is_relative_to(pkg_resolved) or target_path == pkg_resolved:
            errors.append(f"Path escapes package directory: {raw_rel}")
            continue
        if not target_path.is_file():
            errors.append(f"Listed file missing on disk: {rel}")
            continue
        actual_hash, actual_bytes = sha256_file(target_path)
        if actual_bytes != finfo["bytes"]:
            errors.append(f"{rel}: byte size {actual_bytes} != manifest {finfo['bytes']}")
        if actual_hash != finfo["sha256"]:
            errors.append(f"{rel}: sha256 {actual_hash} != manifest {finfo['sha256']}")
        if actual_bytes > 0 and actual_hash == EMPTY_SHA256:
            errors.append(f"{rel}: non-empty file has empty-file sha256")

    if "transcript.jsonl" not in manifest_file_map:
        errors.append("Mandatory file 'transcript.jsonl' is missing from integrity.files")

    if (package_dir / "transcript.md").is_file() and "transcript.md" not in manifest_file_map:
        errors.append("Existing 'transcript.md' is missing from integrity.files")

    for saved_rel, aid in saved_attachments_by_relpath.items():
        if saved_rel not in manifest_file_map:
            errors.append(f"Saved attachment {aid} ({saved_rel}) missing from integrity.files")
        if saved_rel not in disk_attachment_rels:
            errors.append(f"Saved attachment {aid} ({saved_rel}) missing in attachments/")

    for disk_rel in disk_attachment_rels:
        if disk_rel not in saved_attachments_by_relpath:
            errors.append(f"Unreferenced attachment file on disk: {disk_rel}")
        if disk_rel not in manifest_file_map:
            errors.append(f"Attachment file on disk missing from integrity.files: {disk_rel}")

    if errors:
        raise ArchiveValidationError("\n".join(errors))

    return [f"OK: {thread_id} ({len(events)} events, {len(manifest_files)} verified files)"]
