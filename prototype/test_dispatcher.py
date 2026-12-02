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
        "issue": issue or {"number": 7},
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


if __name__ == "__main__":
    unittest.main()
