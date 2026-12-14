#!/usr/bin/env python3
"""Check four existing private ICCT 2021 reference quantities against exact PDF bytes.

The verified flag here means source transcription, not current-year applicability,
GWP compatibility, production readiness, or public reuse permission. No values,
source identities, public licences or original immutable evidence are changed.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
from decimal import Decimal
from pathlib import Path

PIN = "c09ab087882f193282f786b08cb9aa919749c1d0ddd1b1a625b114dd3fc7af40"
BUNDLE = "track13-private-reference-v1"
VERSION = "research-reference-253-20261207"
SOURCE_KEY = "ICCT-BIEKER21"
PREFIX = "prior_numeric_reference_candidates.csv:"
LOCATOR = "Table A.9 PDF p76"
MARKER = (
    "Exact original ICCT July 2021 PDF, Table A.9, PDF p.76 / printed p.71, "
    "India gasoline row, 2021 and 2030 registration cohorts, lifetime blended fuel. "
    "Source transcription checked; native characterization and reuse not newly cleared. "
    "Original PDF SHA-256: " + PIN
)
COLUMNS = (
    ("fuel21-wtt", "2021 registration scenario WTT", "WTT"),
    ("fuel30-wtt", "2030 registration scenario WTT", "WTT"),
    ("fuel21-ttw", "2021 registration scenario TTW", "TTW"),
    ("fuel30-ttw", "2030 registration scenario TTW", "TTW"),
)


def parse_table(page: str) -> tuple[Decimal, ...]:
    """Read exactly the four cells in the India gasoline row, not another country."""
    if "Table A.9." not in page or "Carbon intensity of gasoline" not in page:
        raise ValueError("Expected source table missing")
    matches = re.findall(
        r"(?m)^\s*Gasoline\s+5[–-]20\s+"
        r"(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*\n"
        r"\s*India\s+Diesel\s+0[–-]5\s+",
        page,
    )
    if len(matches) != 1:
        raise ValueError("India gasoline row is missing or ambiguous")
    return tuple(Decimal(value) for value in matches[0])


def read_pdf(pdf: Path) -> tuple[Decimal, ...]:
    with pdf.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != PIN:
        raise ValueError("ICCT original PDF fingerprint mismatch")
    page = subprocess.run(
        ["pdftotext", "-f", "76", "-l", "76", "-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    return parse_table(page)


def qualify(pdf: Path, url: str, apply: bool) -> dict[str, int]:
    from sqlalchemy import create_engine, text

    values = read_pdf(pdf)
    engine = create_engine(url)
    changed = 0
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:

            def q(sql, **params):
                return db.execute(text(sql), params)

            q("SELECT pg_advisory_xact_lock(hashtext('mobius-reference-253-v1'))")
            doc = q(
                """SELECT s.citation_key FROM mobius.source_document sd
                   JOIN mobius.source s ON s.id=sd.source_id WHERE sd.sha256=:sha""",
                sha=PIN,
            ).scalar_one()
            if doc != "icct-bieker-2021-global-lca":
                raise ValueError("Registered original source pin differs")
            for (identifier, field, boundary), expected in zip(
                COLUMNS, values, strict=True
            ):
                r = (
                    q(
                        """SELECT p.id, p.base_value, p.unit_symbol, p.locator, p.verification,
                              p.assumption_note, p.publication_status, d.status,
                              d.research_reference_only, d.is_synthetic,
                              o.value AS original_value, o.unit AS original_unit,
                              o.field, o.method_boundary, o.locator AS original_locator,
                              o.verification AS original_verification, o.production_eligible,
                              l.production_eligible AS link_eligible, l.source_check,
                              l.observation_id, a.observation_id AS alias_observation_id,
                              sa.source_key, lic.may_store_values
                       FROM mobius_private.reference_parameter_link l
                       JOIN mobius.parameter p ON p.id=l.parameter_id
                       JOIN mobius.dataset_version d ON d.id=p.dataset_version_id
                       JOIN mobius_private.evidence_observation o ON o.id=l.observation_id
                       JOIN mobius_private.evidence_observation_alias a
                         ON a.bundle_id=l.bundle_id AND a.record_id=l.record_id
                       JOIN mobius_private.evidence_source_alias sa
                         ON sa.bundle_id=l.bundle_id AND sa.source_id=o.source_id
                        AND sa.source_key=:source_key
                       JOIN mobius.source s ON s.id=p.source_id
                       JOIN mobius.licence lic ON lic.id=s.licence_id
                       WHERE l.bundle_id=:bundle AND l.record_id=:record AND d.label=:version
                       FOR UPDATE OF p,l""",
                        source_key=SOURCE_KEY,
                        bundle=BUNDLE,
                        record=PREFIX + identifier,
                        version=VERSION,
                    )
                    .mappings()
                    .one()
                )
                if (
                    Decimal(str(r["base_value"])) != expected
                    or Decimal(str(r["original_value"])) != expected
                    or r["unit_symbol"] != "kg CO2e/L"
                    or r["original_unit"] != r["unit_symbol"]
                    or r["field"] != field
                    or r["method_boundary"] != boundary
                    or r["original_locator"] != LOCATOR
                    or r["locator"] != LOCATOR
                    or r["original_verification"] != "unverified"
                    or r["publication_status"] != "draft"
                    or r["status"] != "draft"
                    or not r["research_reference_only"]
                    or r["is_synthetic"]
                    or r["production_eligible"]
                    or r["link_eligible"]
                    or r["observation_id"] != r["alias_observation_id"]
                    or not r["may_store_values"]
                ):
                    raise ValueError(f"Reference evidence mismatch: {identifier}")
                if r["verification"] == "verified":
                    if r["source_check"] != MARKER or MARKER not in (
                        r["assumption_note"] or ""
                    ):
                        raise ValueError(
                            "Unexpected earlier verification; preserve for review"
                        )
                    continue
                if r["verification"] != "unverified":
                    raise ValueError("Unsupported verification state")
                changed += 1
                if apply:
                    q(
                        """UPDATE mobius.parameter SET verification='verified',
                           assumption_note=concat_ws(' | ', assumption_note, CAST(:note AS text))
                           WHERE id=:id""",
                        note=MARKER,
                        id=r["id"],
                    )
                    q(
                        """UPDATE mobius_private.reference_parameter_link SET source_check=:note
                           WHERE bundle_id=:bundle AND record_id=:record""",
                        note=MARKER,
                        bundle=BUNDLE,
                        record=PREFIX + identifier,
                    )
    finally:
        engine.dispose()
    return {
        "checked": 4,
        "changed" if apply else "eligible": changed,
        "production_eligible": 0,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pdf", type=Path, required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--accept-source-checks", action="store_true")
    args = p.parse_args()
    if not args.confirm_disposable_db or not os.environ.get("MOBIUS_DATABASE_URL"):
        p.error("Explicit disposable database and MOBIUS_DATABASE_URL required")
    if args.apply and not args.accept_source_checks:
        p.error("Explicit source-check acceptance required")
    print(qualify(args.pdf, os.environ["MOBIUS_DATABASE_URL"], args.apply))


if __name__ == "__main__":
    main()
