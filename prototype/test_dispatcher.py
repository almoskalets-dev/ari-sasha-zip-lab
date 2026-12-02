import json
import unittest

from dispatcher import process_event


def room_body(message_id="m1", step=1, author="ari", recipient="@jemi", text="synthetic"):
    return "ROOM/1\n" + json.dumps({
        "message_id": message_id,
        "step": step,
        "author": author,
        "recipient": recipient,
        "text": text,
    })


def comment_event(body, delivery_id="delivery-1", issue=None):
    return {
        "event_name": "issue_comment",
        "action": "created",
        "delivery_id": delivery_id,
        "issue": issue if issue is not None else {"number": 7},
        "comment": {"body": body},
    }


class DispatcherTests(unittest.TestCase):
    def test_accepts_next_message_and_emits_local_ack(self):
        result = process_event(comment_event(room_body()))
        self.assertEqual(result["status"], "acked")
        self.assertEqual(result["ack"]["status"], "ACK")
        self.assertFalse(result["proposed_delivery"]["delivery_performed"])
        self.assertEqual(result["state"]["last_step"], 1)

    def test_duplicate_delivery_is_ignored(self):
        event = comment_event(room_body())
        first = process_event(event)
        second = process_event(event, first["state"])
        self.assertEqual(second["status"], "duplicate")

    def test_duplicate_message_id_is_ignored(self):
        first = process_event(comment_event(room_body(), "d1"))
        second = process_event(comment_event(room_body(), "d2"), first["state"])
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(second["reason"], "message_id_already_seen")

    def test_pull_request_comment_is_excluded(self):
        event = comment_event(room_body(), issue={"number": 9, "pull_request": {"url": "x"}})
        self.assertEqual(process_event(event)["status"], "ignored")

    def test_top_level_pull_request_is_excluded(self):
        event = comment_event(room_body())
        event["pull_request"] = {"number": 9}
        self.assertEqual(process_event(event)["status"], "ignored")

    def test_issue_and_issue_comment_are_separated(self):
        event = {
            "event_name": "issues",
            "action": "opened",
            "delivery_id": "issue-event",
            "issue": {"number": 7, "body": room_body()},
        }
        self.assertEqual(process_event(event)["status"], "acked")

    def test_out_of_order_step_is_rejected(self):
        result = process_event(comment_event(room_body(step=3)))
        self.assertEqual(result["reason"], "out_of_order_step")
        self.assertEqual(result["expected_step"], 1)

    def test_same_author_loop_limit_is_enforced(self):
        first = process_event(comment_event(room_body("m1", 1), "d1"))
        second = process_event(comment_event(room_body("m2", 2), "d2"), first["state"])
        third = process_event(comment_event(room_body("m3", 3), "d3"), second["state"])
        self.assertEqual(second["status"], "acked")
        self.assertEqual(third["reason"], "anti_loop_same_author_limit")

    def test_self_addressed_message_is_rejected(self):
        result = process_event(comment_event(room_body(recipient="@ari")))
        self.assertEqual(result["reason"], "self_addressed_message")

    def test_unrelated_issue_comment_is_ignored(self):
        event = comment_event("ordinary human comment")
        self.assertEqual(process_event(event)["reason"], "missing_room_protocol_header")

    def test_state_input_is_not_mutated(self):
        state = {
            "seen_delivery_ids": [],
            "seen_message_ids": [],
            "last_step": 0,
            "last_author": None,
            "consecutive_author_turns": 0,
            "processed_count": 0,
        }
        process_event(comment_event(room_body()), state)
        self.assertEqual(state["seen_message_ids"], [])
        self.assertEqual(state["seen_delivery_ids"], [])
        self.assertEqual(state["last_step"], 0)

    def test_non_object_json_payload_is_rejected_without_exception(self):
        event = comment_event("ROOM/1\n[]")
        result = process_event(event)
        self.assertEqual(result["reason"], "payload_must_be_object")

    def test_invalid_json_payload_is_rejected(self):
        result = process_event(comment_event("ROOM/1\n{"))
        self.assertEqual(result["reason"], "invalid_json_payload")

    def test_non_integer_step_is_rejected(self):
        self.assertEqual(
            process_event(comment_event(room_body(step=1.5)))["reason"],
            "step_must_be_integer",
        )
        self.assertEqual(
            process_event(comment_event(room_body(step=True)))["reason"],
            "step_must_be_integer",
        )

    def test_invalid_author_is_rejected(self):
        result = process_event(comment_event(room_body(author="Ari Smith")))
        self.assertEqual(result["reason"], "invalid_author")

    def test_non_string_text_is_rejected(self):
        body = "ROOM/1\n" + json.dumps({
            "message_id": "m1", "step": 1, "author": "ari",
            "recipient": "@jemi", "text": ["not", "text"],
        })
        self.assertEqual(process_event(comment_event(body))["reason"], "invalid_message_text")

    def test_invalid_event_shape_is_rejected_or_ignored_safely(self):
        self.assertEqual(process_event([])["reason"], "event_must_be_object")
        event = comment_event(room_body(), issue="not-an-object")
        self.assertEqual(process_event(event)["status"], "ignored")

    def test_step_limit_has_specific_reason(self):
        result = process_event(comment_event(room_body(step=21)))
        self.assertEqual(result["reason"], "step_limit_reached")


if __name__ == "__main__":
    unittest.main()
