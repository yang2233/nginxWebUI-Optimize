from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.services.www import (
    MANAGED_MARKER,
    WwwError,
    _extract_safely,
    _validate_target,
)


def test_zip_traversal_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../outside.txt", "x")
    target = tmp_path / "site"
    with pytest.raises(WwwError):
        _extract_safely(archive, target)


def test_zip_extract_creates_managed_marker(tmp_path: Path) -> None:
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("index.html", "<h1>ok</h1>")
    target = tmp_path / "site"
    _extract_safely(archive, target)
    assert (target / "index.html").read_text(encoding="utf-8") == "<h1>ok</h1>"
    assert (target / MANAGED_MARKER).is_file()


def test_non_empty_unmanaged_target_rejected(tmp_path: Path) -> None:
    target = tmp_path / "site"
    target.mkdir()
    (target / "existing.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(WwwError):
        _validate_target(target)


def test_managed_target_can_be_reused(tmp_path: Path) -> None:
    target = tmp_path / "site"
    target.mkdir()
    (target / MANAGED_MARKER).write_text("managed", encoding="utf-8")
    (target / "old.txt").write_text("old", encoding="utf-8")
    _validate_target(target)


def test_root_target_rejected() -> None:
    with pytest.raises(WwwError):
        _validate_target(Path("/"))
