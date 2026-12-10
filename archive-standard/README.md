# Archive Standard working area

Active working copy for Archive Standard. v1.2 remains a tested candidate, not a frozen release.

- Editable source and tests: `v1.2_candidate/`
- Exact tested ZIP: `archive_standard_v1_2_candidate_tested.zip`
- Recorded test result: 58 passed, 0 failed, 0 skipped.
- The original v1.1 validator is absent from supplied source material. Do not reconstruct or overwrite v1.1.
- `raw_source/` and `sample_package/` are absent. First real-package validation remains pending.

Run from `archive-standard/v1.2_candidate/`:

```bash
python -m pip install pytest jsonschema rfc3339-validator
PYTHONPATH=v1.2_candidate python -m pytest -q tests/
```
