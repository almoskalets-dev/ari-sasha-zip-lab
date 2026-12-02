#!/usr/bin/env python3
"""Deterministic, offline reducer for synthetic GitHub room events.

This prototype does not call GitHub, post comments, contact AI accounts, or
persist state. It validates an event and emits a proposed ACK/dispatch action.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Any

PROTOCOL_PREFIX = "ROOM/1"
MAX_STEPS = 20
MAX_CONSECUTIVE_TURNS = 2
VALID_RECIPIENT = re.compile(r"^@[a-z][a-z0-9_-]{0,31}$")


def _result(status: str, reason: str, state: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "status": status,
        "reason": reason,
        "state": state,
        **extra,
    }


def _payload_text(event: dict[str, Any]) -> str | None:
    event_name = event.get("event_name")
    action = event.get("action")
    issue = event.get("issue") or {}

    # Pull-request comments arrive through issue_comment too. Never treat them
    # as room messages.
    if issue.get("pull_request") or event.get("pull_request"):
        return None

    if event_name == "issues":
        if action not in {"opened", "edited", "reopened"}:
            return None
        return issue.get("body") or ""

    if event_name == "issue_comment":
        if action != "created":
            return None
        comment = event.get("comment") or {}
        return comment.get("body") or ""

    return None


def process_event(event: dict[str, Any], state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Process one synthetic webhook-shaped event and return proposed action."""
    current = dict(state or {})
    current.setdefault("seen_delivery_ids", [])
    current.setdefault("seen_message_ids", [])
    current.setdefault("last_step", 0)
    current.setdefault("last_author", None)
    current.setdefault("consecutive_author_turns", 0)
    current.setdefault("processed_count", 0)

    delivery_id = str(event.get("delivery_id") or "")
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

    required = ("message_id", "step", "author", "recipient", "text")
    if any(key not in message for key in required):
        return _result("rejected", "missing_required_field", current)

    message_id = str(message["message_id"])
    if message_id in current["seen_message_ids"]:
        if delivery_id:
            current["seen_delivery_ids"].append(delivery_id)
        return _result("duplicate", "message_id_already_seen", current)

    try:
        step = int(message["step"])
    except (ValueError, TypeError):
        return _result("rejected", "step_must_be_integer", current)

    author = str(message["author"]).strip().lower()
    recipient = str(message["recipient"]).strip().lower()
    text = str(message["text"])

    if not message_id or step < 1 or not author or not text.strip():
        return _result("rejected", "invalid_message_values", current)
    if not VALID_RECIPIENT.fullmatch(recipient):
        return _result("rejected", "invalid_recipient_format", current)
    if recipient[1:] == author:
        return _result("rejected", "self_addressed_message", current)
    if step != current["last_step"] + 1:
        return _result("rejected", "out_of_order_step", current,
                       expected_step=current["last_step"] + 1)
    if step > MAX_STEPS:
        return _result("rejected", "step_limit_reached", current)

    if author == current["last_author"]:
        consecutive = current["consecutive_author_turns"] + 1
    else:
        consecutive = 1
    if consecutive > MAX_CONSECUTIVE_TURNS:
        return _result("rejected", "anti_loop_same_author_limit", current)

    # ACK is a local state transition only. No GitHub comment is posted.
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
        ack={
            "message_id": message_id,
            "step": step,
            "status": "ACK",
        },
        proposed_delivery={
            "recipient": recipient,
            "text": text,
            "delivery_performed": False,
        },
    )


def main() -> None:
    event = json.load(sys.stdin)
    state = json.load(sys.stdin) if False else None
    print(json.dumps(process_event(event, state), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
