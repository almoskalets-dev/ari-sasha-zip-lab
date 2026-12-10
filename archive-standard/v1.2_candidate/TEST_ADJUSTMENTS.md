# Test adjustment record

The original source ZIP produced 53 passed and 5 failed in its baseline run. The five failures were expectation-layer mismatches: three path cases were rejected by manifest JSON Schema before logical path validation, and `after_seq` values `-1` and `0` were rejected by the schema minimum before logical range validation.

The tests were adjusted to assert the actual failure layer and message. The schema and validator implementation were left unchanged. Additional path examples that pass schema validation are asserted against the logical `Unsafe or forbidden path in integrity.files` message. The `99` gap bound is asserted against the logical range message with the fixture's two events.

A subsequent full run completed with 58 passed, 0 failed, 0 skipped. See `reports/pytest-v1.2.txt`.
