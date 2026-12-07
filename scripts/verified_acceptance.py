"""Verify actual artifact bytes before the independent Track 3 arithmetic checker.

Manifest is JSON {"files":[{"path":"relative/path.pdf","sha256":"..."}]}.
For production_candidate references only: source manifest is pinned by use.source_manifest_sha256
(raw bytes), snapshot by canonical JSON SHA, and product-system export by raw bytes SHA.
This proves content identity, not scientific accuracy, licence permission, or engine execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def digest_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def checked_sha(value: Any) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("invalid SHA-256")
    return value


def verify_artifacts(
    ref: dict[str, Any],
    result: dict[str, Any],
    snapshot: Path,
    product: Path,
    manifest: Path,
    source_root: Path,
) -> dict[str, Any]:
    if ref.get("mode") != "production_candidate" or result.get("mode") != ref["mode"]:
        raise ValueError("verified artifact mode requires production_candidate exports")
    if (
        not ref.get("dataset_version")
        or not isinstance(result.get("engine_version"), str)
        or not result["engine_version"].strip()
    ):
        raise ValueError("missing dataset or engine version")
    snapshot_digest = digest_json(json.loads(snapshot.read_text(encoding="utf-8")))
    product_digest = hash_file(product)
    for key, actual in [
        ("snapshot_sha256", snapshot_digest),
        ("product_system_sha256", product_digest),
    ]:
        if (
            checked_sha(ref.get(key)) != actual
            or checked_sha(result.get(key)) != actual
        ):
            raise ValueError(f"{key} byte/content mismatch")
    manifest_digest = hash_file(manifest)
    if checked_sha(ref["use"].get("source_manifest_sha256")) != manifest_digest:
        raise ValueError("source manifest byte mismatch")
    records = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    if not isinstance(records, list) or not records:
        raise ValueError("source manifest is empty")
    root = source_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("source root is not a directory")
    hashes = set()
    paths = set()
    for row in records:
        rel = Path(row["path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("unsafe manifest path")
        path = (root / rel).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path in paths:
            raise ValueError("unsafe or duplicate source path")
        paths.add(path)
        expected = checked_sha(row["sha256"])
        if hash_file(path) != expected:
            raise ValueError("source document byte mismatch: " + str(rel))
        hashes.add(expected)
    needed = {checked_sha(row.get("source_sha256")) for row in ref["inventory"]}
    if not needed or not needed <= hashes:
        raise ValueError("inventory source is not backed by manifest bytes")
    # The use source manifest binds the complete document set; exact mapping of use inputs
    # to locators is still an independent scientific review, not inferred from the digest.
    return {
        "snapshot_sha256": snapshot_digest,
        "product_system_sha256": product_digest,
        "source_manifest_sha256": manifest_digest,
        "verified_document_count": len(paths),
        "verified_inventory_document_count": len(needed),
        "byte_identity_only": True,
    }


def main() -> int:
    from independent_acceptance import compare, compare_rerun

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("engine_result", type=Path)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--product-system", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--rerun", type=Path)
    args = parser.parse_args()
    ref = json.loads(args.reference.read_text(encoding="utf-8"))
    result = json.loads(args.engine_result.read_text(encoding="utf-8"))
    verified = verify_artifacts(
        ref,
        result,
        args.snapshot,
        args.product_system,
        args.source_manifest,
        args.source_root,
    )
    report = compare(ref, result)
    report["artifact_identity"] = verified
    if args.rerun:
        other = json.loads(args.rerun.read_text(encoding="utf-8"))
        verify_artifacts(
            ref,
            other,
            args.snapshot,
            args.product_system,
            args.source_manifest,
            args.source_root,
        )
        report["V18_exact_output_regression"] = compare_rerun(result, other)
    report["production_certified"] = False
    report["execution_warning"] = (
        "No engine run initiated here; rerun outputs must come from independent real engine executions."
    )
    print(json.dumps(report, indent=2))
    return (
        0
        if all(report[k] for k in ("V10_arithmetic", "V14_arithmetic", "stage_closure"))
        and report.get("V18_exact_output_regression", True)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
