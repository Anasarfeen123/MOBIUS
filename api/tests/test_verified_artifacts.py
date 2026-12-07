"""Independent source-byte identity tests with invented temporary documents."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from verified_acceptance import digest_json, hash_file, verify_artifacts


def setup(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    source = root / "source.txt"
    source.write_text("fictional source fixture")
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text('{"scenario":1}')
    product = tmp_path / "product.json"
    product.write_text("fictional product fixture")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"files": [{"path": "source.txt", "sha256": hash_file(source)}]})
    )
    shared = {
        "mode": "production_candidate",
        "snapshot_sha256": digest_json({"scenario": 1}),
        "product_system_sha256": hash_file(product),
    }
    ref = {
        **shared,
        "dataset_version": "illustrative",
        "inventory": [{"source_sha256": hash_file(source)}],
        "use": {"source_manifest_sha256": hash_file(manifest)},
    }
    result = {**shared, "engine_version": "fictional"}
    return ref, result, snapshot, product, manifest, root


def test_artifact_verification(tmp_path):
    args = setup(tmp_path)
    assert verify_artifacts(*args)["verified_document_count"] == 1


@pytest.mark.parametrize("which", [2, 3, 4])
def test_tampering_rejected(tmp_path, which):
    args = setup(tmp_path)
    args[which].write_text("{}")
    with pytest.raises(ValueError, match="mismatch"):
        verify_artifacts(*args)


def test_document_tampering(tmp_path):
    args = setup(tmp_path)
    (args[-1] / "source.txt").write_text("changed")
    with pytest.raises(ValueError, match="source document byte mismatch"):
        verify_artifacts(*args)


def test_unlisted_source_rejected(tmp_path):
    args = setup(tmp_path)
    args[0]["inventory"][0]["source_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="not backed"):
        verify_artifacts(*args)


def test_path_escape_rejected(tmp_path):
    args = setup(tmp_path)
    manifest = args[4]
    manifest.write_text(
        json.dumps({"files": [{"path": "../product.json", "sha256": hash_file(args[3])}]})
    )
    args[0]["use"]["source_manifest_sha256"] = hash_file(manifest)
    with pytest.raises(ValueError, match="unsafe"):
        verify_artifacts(*args)
