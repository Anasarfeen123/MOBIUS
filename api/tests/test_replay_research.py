"""Offline archive/replay safety checks."""

import importlib.util
import zipfile
from pathlib import Path

import pytest


def load_runner():
    path = Path(__file__).resolve().parents[2] / "scripts" / "replay_research.py"
    spec = importlib.util.spec_from_file_location("replay_research", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pinned_archive_tamper(tmp_path):
    runner = load_runner()
    archive = tmp_path / "archive.zip"
    archive.write_bytes(b"first")
    pinned = runner.digest(archive)
    runner.check_archive(archive, pinned)
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError, match="altered"):
        runner.check_archive(archive, pinned)


@pytest.mark.parametrize("name", ["bundle/../escape", "../escape", "other/x", "/bundle/x"])
def test_unsafe_archive_path(tmp_path, name):
    runner = load_runner()
    archive = tmp_path / "archive.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(name, "bad")
    with pytest.raises(ValueError, match="Unsafe"):
        runner.extract_archive(archive, tmp_path / "out", "bundle")


def test_valid_archive(tmp_path):
    runner = load_runner()
    archive = tmp_path / "archive.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bundle/test.txt", "good")
    root = runner.extract_archive(archive, tmp_path / "out", "bundle")
    assert (root / "test.txt").read_text() == "good"


def test_private_output_outside_repo():
    runner = load_runner()
    with pytest.raises(ValueError, match="outside"):
        runner.outside_repo(runner.REPO / "data/private")
    assert len(runner.PHASES["all"]) == 8
    assert runner.PHASES["final"] == ("MOBIUS_FINAL_38",)
