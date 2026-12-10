from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from test_corrupted_packages import schemas_dir, write_valid_package
from validate_archive import ArchiveValidationError, validate_package


def test_nested_symlink_dir_escaping_package_rejected(tmp_path: Path, schemas_dir: Path) -> None:
    outside_dir = tmp_path / "outside_target_dir"
    outside_dir.mkdir()
    outside_file = outside_dir / "payload.txt"
    raw = b"external via nested symlink dir\n"
    outside_file.write_bytes(raw)

    pkg = tmp_path / "pkg_nested_symlink_dir"
    write_valid_package(pkg)

    hop_dir = pkg / "attachments" / "hop"
    try:
        os.symlink(outside_dir, hop_dir, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Directory symlink not permitted in environment: {exc}")

    rel = "attachments/hop/payload.txt"
    mpath = pkg / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest["integrity"]["files"].append(
        {
            "path": rel,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        }
    )
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArchiveValidationError, match="Path escapes package directory"):
        validate_package(pkg, schemas_dir)
