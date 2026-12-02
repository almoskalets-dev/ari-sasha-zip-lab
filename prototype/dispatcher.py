#!/usr/bin/env python3
"""Deterministic, offline reducer for synthetic GitHub room events.

No GitHub writes, network calls, AI account access, or durable storage occur.
The reducer validates an event and emits a local ACK plus a proposed delivery.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from typing import Any

PROTOCOL_PREFIX = "ROOM/1"
MAX_STEPS = 20
MAX_CONSECUTIVE_TURNS = 2
MAX_TEXT_LENGTH = 10_000
VALID_ACTOR = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
VALID_RECIPIENT = re.compile(r"^@[a-z][a-z0-9_-]{0,31}$")


def _result(status: str, reason: str, state: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"status": status, "reason": reason, "state": state, **extra}


def _payload_text(event: dict[str, Any]) -> str | None:
    """Return a supported issue/comment body, or None for unsupported events."""
    issue = event.get("issue")
    if not isinstance(issue, dict):
        return None

    # GitHub represents pull-request comments as issue_comment events too.
    if issue.get("pull_request") or event.get("pull_request"):
        return None

    event_name = event.get("event_name")
    action = event.get("action")

    if event_name == "issues":
        if action not in {"opened", "edited", "reopened"}:
            return None
        body = issue.get("body")
        return body if isinstance(body, str) else ""

    if event_name == "issue_comment":
        if action != "created":
            return None
        comment = event.get("comment")
        if not isinstance(comment, dict):
            return None
        body = comment.get("body")
        return body if isinstance(body, str) else ""

    return None


def _initial_state(state: dict[str, Any] | None) -> dict[str, Any]:
    # Deep copy matters: a shallow copy would mutate the caller's nested lists.
    current = copy.deepcopy(state) if isinstance(state, dict) else {}
    defaults = {
        "seen_delivery_ids": [],
        "seen_message_ids": [],
        "last_step": 0,
        "last_author": None,
        "consecutive_author_turns": 0,
        "processed_count": 0,
    }
    for key, default in defaults.items():
        if key not in current:
            current[key] = default
    # Keep malformed externally supplied state from crashing the reducer.
    for key in ("seen_delivery_ids", "seen_message_ids"):
        if not isinstance(current.get(key), list):
            current[key] = []
    if type(current.get("last_step")) is not int or current["last_step"] < 0:
        current["last_step"] = 0
    if type(current.get("consecutive_author_turns")) is not int or current["consecutive_author_turns"] < 0:
        current["consecutive_author_turns"] = 0
    if type(current.get("processed_count")) is not int or current["processed_count"] < 0:
        current["processed_count"] = 0
    return current


def process_event(event: dict[str, Any], state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Process one synthetic webhook-shaped event and return a proposed action."""
    current = _initial_state(state)
    if not isinstance(event, dict):
        return _result("rejected", "event_must_be_object", current)

    raw_delivery_id = event.get("delivery_id")
    delivery_id = raw_delivery_id.strip() if isinstance(raw_delivery_id, str) else ""
    if delivery_id and delivery_id in current["seen_delivery_ids"]:
        return _result("duplicate", "delivery_already_seen", current)

    body = _payload_text(event)
    if body is None:
        return _result("ignored", "unsupported_event_or_pull_request", current)
    if not body.startswith(PROTOCOL_PREFIX + "\n"):
        return _result("ignored", "missing_room_protocol_header", current)

    try:
        message = json.loads(body.split("\n", 1)[1])
    except (ValueError, TypeError):
        return _result("rejected", "invalid_json_payload", current)

    if not isinstance(message, dict):
        return _result("rejected", "payload_must_be_object", current)

    required = ("message_id", "step", "author", "recipient", "text")
    if any(key not in message for key in required):
        return _result("rejected", "missing_required_field", current)

    message_id = message["message_id"]
    step = message["step"]
    author = message["author"]
    recipient = message["recipient"]
    text = message["text"]

    if not isinstance(message_id, str) or not message_id.strip():
        return _result("rejected", "invalid_message_id", current)
    if message_id in current["seen_message_ids"]:
        if delivery_id:
            current["seen_delivery_ids"].append(delivery_id)
        return _result("duplicate", "message_id_already_seen", current)
    # bool is a subclass of int in Python, so use exact type checks.
    if type(step) is not int:
        return _result("rejected", "step_must_be_integer", current)
    if not isinstance(author, str) or not VALID_ACTOR.fullmatch(author.strip().lower()):
        return _result("rejected", "invalid_author", current)
    if not isinstance(recipient, str) or not VALID_RECIPIENT.fullmatch(recipient.strip().lower()):
        return _result("rejected", "invalid_recipient_format", current)
    if not isinstance(text, str) or not text.strip():
        return _result("rejected", "invalid_message_text", current)
    if len(text) > MAX_TEXT_LENGTH:
        return _result("rejected", "message_text_too_long", current)

    author = author.strip().lower()
    recipient = recipient.strip().lower()
    if step < 1:
        return _result("rejected", "invalid_step", current)
    if step > MAX_STEPS:
        return _result("rejected", "step_limit_reached", current)
    if recipient[1:] == author:
        return _result("rejected", "self_addressed_message", current)
    if step != current["last_step"] + 1:
        return _result(
            "rejected",
            "out_of_order_step",
            current,
            expected_step=current["last_step"] + 1,
        )

    consecutive = (
        current["consecutive_author_turns"] + 1
        if author == current["last_author"]
        else 1
    )
    if consecutive > MAX_CONSECUTIVE_TURNS:
        return _result("rejected", "anti_loop_same_author_limit", current)

    # This is a local ACK only. It is not posted to GitHub and does not deliver.
    current["seen_message_ids"].append(message_id)
    if delivery_id:
        current["seen_delivery_ids"].append(delivery_id)
    current["last_step"] = step
    current["last_author"] = author
    current["consecutive_author_turns"] = consecutive
    current["processed_count"] += 1

    return _result(
        "acked",
        "validated_and_queued_for_delivery",
        current,
        ack={"message_id": message_id, "step": step, "status": "ACK"},
        proposed_delivery={
            "recipient": recipient,
            "text": text,
            "delivery_performed": False,
        },
    )


def main() -> None:
    event = json.load(sys.stdin)
    print(json.dumps(process_event(event), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
