# Status: v1.2 candidate

Last updated (UTC): 2026-11-27T22:47:22Z

## Test run

- Full suite: **58 passed, 0 failed, 0 skipped**.
- Environment: Python 3.13.5, pytest 9.0.2, jsonschema 4.26.0, rfc3339-validator 0.1.4.
- The nested symlink-directory escape test executed and passed on this Linux environment; it was not skipped.
- Full output: `reports/pytest-v1.2.txt`.

## Test changes in this work session

Only these four test files were edited; validator code and both schemas were not changed:

- `tests/test_v1_2_edge_cases.py`: path cases now assert schema-layer versus `is_safe_relative_path()` failure messages; attachment filename traversal asserts its specific validation message.
- `tests/test_v1_2_audit_fixes.py`: drive/backslash cases now expect the actual layer that rejects each path.
- `tests/test_v1_2_final_audit.py`: `-1`, `0`, booleans, and `99` assert their distinct schema/logic messages.
- `tests/test_v1_2_patch_final.py`: the logic-layer integer-bound test now uses only `99`, which passes schema and exceeds the two-event fixture's `max_seq`.

All negative `pytest.raises(ArchiveValidationError)` assertions in the suite now include a specific `match`.

## Remaining blockers before freeze

- `v1.1/validate_archive.py` is absent from the source material; v1.1 was not modified.
- `raw_source/` and `sample_package/` are absent.
- No first real archive package has been validated.
- Notion and Airtable were not modified.

**Decision:** v1.2 remains a tested candidate. Do not freeze it until the original v1.1 validator, raw source materials, and first real package are available and the real-package comparison succeeds.
