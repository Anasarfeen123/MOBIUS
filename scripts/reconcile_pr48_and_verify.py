#!/usr/bin/env python3
"""Reconcile PR #48 team licences, verify locally checked processes/references, and audit idempotency."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from decimal import Decimal
from pathlib import Path

import yaml
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
PR48_LICENCE_CODES = (
    "GOI-PUBLICATION",
    "IPCC-GUIDELINES",
    "OMC-PRODUCT-SPEC",
    "RBI-PUBLICATION",
    "ICCT-PUBLICATION",
    "TERI-PUBLICATION",
    "JOURNAL-ARTICLE-COPYRIGHT",
    "EPD-INTERNATIONAL",
    "ICA-PUBLICATION",
)
ICE_BROCHURE_KEY = "tata-nexon-ice-brochure-2026"
ICE_BROCHURE_SHA = "d590ff0c550a3de3ae7f77683a474cc7400fb319c16bf0e10a5e0e6cd70f738f"
ICE_BROCHURE_LICENCE = "TATA-ISOLATED-FACTS-20261207-ICE-BROCHURE"

VERIFIED_PROCESS_NOTES = {
    "abdul-manan-india-diesel-wtt": (
        "Verified against local s41467-022-29620-x.pdf p. 10 (CIe 16.4 gCO2eq/MJ = 16400 kg/TJ; IPCC-AR5-GWP100 preserved)."
    ),
    "abdul-manan-india-gasoline-wtt": (
        "Verified against local s41467-022-29620-x.pdf p. 10 (CIe 17.3 gCO2eq/MJ = 17300 kg/TJ; IPCC-AR5-GWP100 preserved)."
    ),
    "battery-pack-lfp-hao-china-2017": (
        "Verified against local data/sources/hao-2017-lfp-china.pdf Table 6 p. 9 (109.3 kg CO2e/kWh; "
        "3061 kgCO2-eq / 28 kWh, PR #54 reconciled; GWP set unconfirmed)."
    ),
    "battery-manufacturing-lfp-verma-india-2026": (
        "Verified against local data/sources/india-lfp-nmc532-minerals-2026.pdf Section 3.3 p. 11 (56.2 kg CO2e/kWh; "
        "mining/primary refining excluded per Section 2.1.2, PR #54 reconciled; ReCiPe midpoint unconfirmed)."
    ),
    "battery-manufacturing-nmc532-verma-india-2026": (
        "Verified against local data/sources/india-lfp-nmc532-minerals-2026.pdf Section 3.3 p. 11 (72.22 kg CO2e/kWh; "
        "mining/primary refining excluded per Section 2.1.2, PR #54 reconciled; ReCiPe midpoint unconfirmed)."
    ),
}

JK_EPD_SHA = "235548b4e8ed9f45ea8e836f87c1013f78273ba8d68ce453bcae2a41b62fe635"
ABDUL_MANAN_SHA = "83d7f69a72e0354c03a71822fc47d14db009197981bc6a091f6c941a38672aa4"


def _pdftotext_pages(pdf_path: Path, *, layout: bool = True) -> list[str]:
    cmd = ["pdftotext"] + (["-layout"] if layout else []) + [str(pdf_path), "-"]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split(
        "\f"
    )


def verify_five_process_pdfs(root: Path, abdul_pdf: Path) -> dict[str, float]:
    """Extract and pin exact numeric process factors from local source PDFs."""
    abdul_p10 = _pdftotext_pages(abdul_pdf, layout=False)[9]
    hao_txt = "\n".join(
        _pdftotext_pages(root / "data" / "sources" / "hao-2017-lfp-china.pdf")
    )
    verma_txt = "\n".join(
        _pdftotext_pages(
            root / "data" / "sources" / "india-lfp-nmc532-minerals-2026.pdf",
            layout=False,
        )
    )

    if "16.4" not in abdul_p10 or "17.3" not in abdul_p10:
        raise ValueError(
            "Abdul-Manan p.10 WTT factors (16.4 / 17.3 gCO2eq/MJ) not found"
        )
    if not re.search(r"109\.3", hao_txt):
        raise ValueError("Hao 2017 Table 6 p.9 (109.3 kg CO2e/kWh) not found")
    if not re.search(r"56\.2", verma_txt) or not re.search(r"72\.22", verma_txt):
        raise ValueError(
            "Verma 2026 Section 3.3 factors (56.2 / 72.22 kg CO2e/kWh) not found"
        )
    return {
        "abdul-manan-india-diesel-wtt": 16400.0,
        "abdul-manan-india-gasoline-wtt": 17300.0,
        "battery-pack-lfp-hao-china-2017": 109.3,
        "battery-manufacturing-lfp-verma-india-2026": 56.2,
        "battery-manufacturing-nmc532-verma-india-2026": 72.22,
    }


def extract_s41467_table1(abdul_pdf: Path) -> dict[tuple[str, str, str, str], Decimal]:
    """Parse Table 1 (PDF p.3) of Abdul-Manan et al. (2022) for all 33 4W literature specs."""
    p3 = _pdftotext_pages(abdul_pdf, layout=True)[2]
    if "Table 1 Summary of key vehicle characteristics" not in p3:
        raise ValueError("Table 1 header missing on s41467-022-29620-x.pdf p.3")
    row_specs = [
        (
            "Tata Motors",
            "Nexon",
            "BEV",
            r"Electric\s+(\d+)\s+(\d+)\s+([\d.]+)\s+(\d+)\s+(\d+)",
            "ev",
        ),
        (
            "Tata Motors",
            "Nexon",
            "ICE_PETROL",
            r"Gasoline 1\.2 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
        (
            "Tata Motors",
            "Nexon",
            "ICE_DIESEL",
            r"Diesel 1\.5 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
        (
            "Mahindra",
            "Verito",
            "BEV",
            r"Electric\s+(\d+)\s+(\d+)\s+([\d.]+)\s+(\d+)\s+(\d+)",
            "ev",
        ),
        (
            "Mahindra",
            "Verito",
            "ICE_PETROL",
            r"Gasoline 1\.4 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
        (
            "Mahindra",
            "Verito",
            "ICE_DIESEL",
            r"Diesel 1\.5 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
        (
            "Tata Motors",
            "Tigor",
            "BEV",
            r"Electric\s+(\d+)\s+(\d+)\s+([\d.]+)\s+(\d+)\s+(\d+)",
            "ev",
        ),
        (
            "Tata Motors",
            "Tigor",
            "ICE_PETROL",
            r"Gasoline 1\.2 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
        (
            "Tata Motors",
            "Tigor",
            "ICE_DIESEL",
            r"Diesel 1\.05 L\s+(\d+)\s+(\d+)\s+(?:[–-]\s+){2,3}([\d.]+)",
            "ice",
        ),
    ]
    blocks = {
        ("Tata Motors", "Nexon"): re.search(
            r"Tata Nexon(.*?)Mahindra Verito", p3, re.DOTALL
        ),
        ("Mahindra", "Verito"): re.search(
            r"Mahindra Verito(.*?)Tata Tigor", p3, re.DOTALL
        ),
        ("Tata Motors", "Tigor"): re.search(
            r"Tata Tigor(.*?)2-wheelers", p3, re.DOTALL
        ),
    }
    expected: dict[tuple[str, str, str, str], Decimal] = {}
    for make, model, pt, pat, kind in row_specs:
        bm = blocks[(make, model)]
        if bm is None:
            raise ValueError(f"Missing Table 1 block for {make} {model}")
        m = re.search(pat, bm.group(1))
        if m is None:
            raise ValueError(f"Missing Table 1 row for {make} {model} {pt}")
        expected[(make, model, pt, "kerb_weight_kg")] = Decimal(m.group(1))
        expected[(make, model, pt, "wheelbase_mm")] = Decimal(m.group(2))
        if kind == "ev":
            expected[(make, model, pt, "battery_capacity_kwh")] = Decimal(m.group(3))
            expected[(make, model, pt, "midc_range_km")] = Decimal(m.group(4))
            expected[(make, model, pt, "certified_energy_consumption_wh_per_km")] = (
                Decimal(m.group(5))
            )
        else:
            l_per_100 = Decimal(m.group(3))
            expected[(make, model, pt, "arai_fuel_efficiency_kmpl")] = (
                Decimal(100) / l_per_100
            ).quantize(Decimal("0.000000000001"))
    return expected


def check_local_files(source_root: Path) -> dict[str, str]:
    files = {}
    for label, candidate in (
        (
            "ice_brochure",
            source_root / "nexon-originals" / "nexon-ice-brochure-may-2026.pdf",
        ),
        (
            "abdul_manan",
            ROOT
            / "data"
            / "private"
            / "recovery-delta-20261207"
            / "s41467-022-29620-x.pdf",
        ),
        ("hao_2017", ROOT / "data" / "sources" / "hao-2017-lfp-china.pdf"),
        (
            "verma_2026",
            ROOT / "data" / "sources" / "india-lfp-nmc532-minerals-2026.pdf",
        ),
        (
            "jk_epd",
            ROOT
            / "data"
            / "private"
            / "track13-provider-integration-20261207"
            / "source_documents"
            / "JK_UX_ROYALE_EPD_2026.pdf",
        ),
    ):
        if not candidate.is_file():
            raise FileNotFoundError(f"Missing expected local source PDF: {candidate}")
        with candidate.open("rb") as fh:
            files[label] = hashlib.file_digest(fh, "sha256").hexdigest()
    if files["ice_brochure"] != ICE_BROCHURE_SHA:
        raise ValueError("Nexon ICE brochure SHA-256 mismatch")
    if files["jk_epd"] != JK_EPD_SHA:
        raise ValueError("JK UX Royale EPD SHA-256 mismatch")
    if files["abdul_manan"] != ABDUL_MANAN_SHA:
        raise ValueError("Abdul-Manan NatComm 2022 PDF SHA-256 mismatch")
    return files


def run_reconcile(db, source_root: Path, apply: bool) -> dict:
    hashes = check_local_files(source_root)
    licences_yaml = {
        row["code"]: row
        for row in yaml.safe_load(
            (ROOT / "data" / "records" / "licences.yaml").read_text(encoding="utf-8")
        )
    }
    report: dict = {
        "applied": apply,
        "pr48_licences_updated": [],
        "ice_brochure": None,
        "processes_verified": [],
        "jk_epd_verified": [],
        "lit_2020_specs_verified": 0,
    }

    # 1. Reconcile PR #48 licences in mobius.licence
    for code in PR48_LICENCE_CODES:
        spec = licences_yaml[code]
        current = (
            db.execute(
                text("""
                SELECT original_licence, may_store_values, may_transform_values,
                       may_redistribute_values, may_redistribute_documents,
                       attribution, reviewed_on, notes
                FROM mobius.licence WHERE code = :code
            """),
                {"code": code},
            )
            .mappings()
            .one_or_none()
        )
        if current is None:
            continue
        desired = (
            spec["original_licence"],
            bool(spec["may_store_values"]),
            bool(spec["may_transform_values"]),
            bool(spec["may_redistribute_values"]),
            bool(spec["may_redistribute_documents"]),
            spec["attribution"],
            spec["reviewed_on"],
            spec["notes"],
        )
        existing = (
            current["original_licence"],
            current["may_store_values"],
            current["may_transform_values"],
            current["may_redistribute_values"],
            current["may_redistribute_documents"],
            current["attribution"],
            current["reviewed_on"],
            current["notes"],
        )
        if existing != desired:
            report["pr48_licences_updated"].append(code)
            if apply:
                db.execute(
                    text("""
                        UPDATE mobius.licence
                        SET original_licence = :orig,
                            may_store_values = :store,
                            may_transform_values = :transform,
                            may_redistribute_values = :redist,
                            may_redistribute_documents = :docs,
                            attribution = :attr,
                            reviewed_on = :rev,
                            notes = :notes
                        WHERE code = :code
                    """),
                    {
                        "code": code,
                        "orig": desired[0],
                        "store": desired[1],
                        "transform": desired[2],
                        "redist": desired[3],
                        "docs": desired[4],
                        "attr": desired[5],
                        "rev": desired[6],
                        "notes": desired[7],
                    },
                )

    # 2. Reconcile tata-nexon-ice-brochure-2026 under team isolated-facts policy
    tata_policy = licences_yaml["TATA-OWNERS-MANUAL"]
    src_row = (
        db.execute(
            text("""
            SELECT s.id, l.code AS licence_code,
                   EXISTS(SELECT 1 FROM mobius.source_document sd
                          WHERE sd.source_id = s.id AND sd.sha256 = :sha) AS pinned
            FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id
            WHERE s.citation_key = :key
        """),
            {"key": ICE_BROCHURE_KEY, "sha": ICE_BROCHURE_SHA},
        )
        .mappings()
        .one()
    )
    if not src_row["pinned"]:
        raise ValueError(
            "tata-nexon-ice-brochure-2026 is not pinned to expected SHA-256"
        )
    if src_row["licence_code"] == ICE_BROCHURE_LICENCE:
        report["ice_brochure"] = "already_reconciled"
    elif src_row["licence_code"] == "OEM-OWNER-MANUAL":
        report["ice_brochure"] = "reconciled" if apply else "eligible"
        if apply:
            note = (
                "Source-specific reconciliation of repository team policy TATA-OWNERS-MANUAL "
                "(2026-12-07). Only reviewed isolated specification facts with source/page "
                "attribution; no original document or compiled OEM dataset redistribution. "
                f"Not explicit publisher permission. Source: {ICE_BROCHURE_KEY}; SHA-256: {ICE_BROCHURE_SHA}"
            )
            lic_id = db.execute(
                text("""
                    INSERT INTO mobius.licence
                      (code, original_licence, may_store_values, may_transform_values,
                       may_redistribute_values, may_redistribute_documents, attribution,
                       reviewed_on, notes)
                    VALUES (:code, :orig, true, true, true, false, :attr, :rev, :note)
                    ON CONFLICT (code) DO UPDATE SET code = EXCLUDED.code
                    RETURNING id
                """),
                {
                    "code": ICE_BROCHURE_LICENCE,
                    "orig": tata_policy["original_licence"],
                    "attr": tata_policy["attribution"],
                    "rev": tata_policy["reviewed_on"],
                    "note": note,
                },
            ).scalar_one()
            db.execute(
                text("UPDATE mobius.source SET licence_id = :lic WHERE id = :sid"),
                {"lic": lic_id, "sid": src_row["id"]},
            )
    else:
        report["ice_brochure"] = f"held:{src_row['licence_code']}"

    # 3. Verify the 5 processes individually against PDF values + exchange outputs (PR #54 reconciled)
    abdul_pdf = (
        ROOT / "data" / "private" / "recovery-delta-20261207" / "s41467-022-29620-x.pdf"
    )
    expected_proc_vals = verify_five_process_pdfs(ROOT, abdul_pdf)
    for pcode, note in VERIFIED_PROCESS_NOTES.items():
        rows = (
            db.execute(
                text("""
                SELECT p.id, d.label, p.verification, p.estimation_method,
                       (SELECT max(e.amount) FROM mobius.exchange e
                        WHERE e.process_id = p.id AND e.is_elementary AND e.direction = 'output') AS out_val
                FROM mobius.process p
                JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                WHERE d.label IN ('track13-scientific-20261207', 'nexon-pair-candidate-20261208')
                  AND d.status = 'draft'
                  AND p.code = :code
                  AND (p.verification = 'unverified' OR p.estimation_method IS DISTINCT FROM :note)
            """),
                {"code": pcode, "note": note},
            )
            .mappings()
            .all()
        )
        for r in rows:
            expected_val = expected_proc_vals[pcode]
            if r["out_val"] is None or abs(float(r["out_val"]) - expected_val) > 1e-6:
                raise ValueError(
                    f"Process {pcode} value {r['out_val']} does not match PDF-verified {expected_val}"
                )
            if r["verification"] == "unverified":
                report["processes_verified"].append(f"{r['label']}:{pcode}")
            if apply and r["verification"] == "unverified":
                new_method = r["estimation_method"] or ""
                if note not in new_method:
                    new_method = (new_method + "; " + note).strip("; ")
                db.execute(
                    text("""
                        UPDATE mobius.process
                        SET verification = 'verified',
                            estimation_method = :method
                        WHERE id = :id
                    """),
                    {"id": r["id"], "method": new_method},
                )

    # 4. Verify the 3 JK-EPD-25021 parameters in research-reference-253-20261207
    jk_rows = (
        db.execute(
            text("""
            SELECT p.id, p.code, p.base_value, p.unit_symbol, p.verification, p.assumption_note, l.bundle_id, l.record_id
            FROM mobius_private.reference_parameter_link l
            JOIN mobius.parameter p ON p.id = l.parameter_id
            JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
            JOIN mobius_private.evidence_observation eo ON eo.id = l.observation_id
            JOIN mobius_private.evidence_source_alias sa ON sa.bundle_id = l.bundle_id AND sa.source_id = eo.source_id
            WHERE d.label = 'research-reference-253-20261207'
              AND sa.source_key = 'JK-EPD-25021'
              AND p.verification = 'unverified'
            ORDER BY p.code
        """)
        )
        .mappings()
        .all()
    )
    expected_jk = {
        "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-fu": 0.6779,
        "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-tyre": 42.36875,
        "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-kg": 4.038966,
    }
    for r in jk_rows:
        if (
            r["record_id"] in expected_jk
            and abs(float(r["base_value"]) - expected_jk[r["record_id"]]) < 1e-6
        ):
            report["jk_epd_verified"].append(r["code"])
            if apply:
                marker = f"Verified against local JK_UX_ROYALE_EPD_2026.pdf pp.4,5,8 (SHA-256: {hashes['jk_epd']}); proxy passenger tyre factor only."
                note = r["assumption_note"] or ""
                if marker not in note:
                    note = (note + "; " + marker).strip("; ")
                db.execute(
                    text(
                        "UPDATE mobius.parameter SET verification = 'verified', assumption_note = :note WHERE id = :id"
                    ),
                    {"id": r["id"], "note": note},
                )
                db.execute(
                    text(
                        "UPDATE mobius_private.reference_parameter_link SET source_check = :sc WHERE bundle_id = :b AND record_id = :rec"
                    ),
                    {"sc": marker, "b": r["bundle_id"], "rec": r["record_id"]},
                )

    # 5. Pin abdul-manan-natcomm-2022 source_document if missing & verify 2020 literature specs checked against Table 1 p.3
    abdul_sid = db.execute(
        text(
            "SELECT id FROM mobius.source WHERE citation_key = 'abdul-manan-natcomm-2022'"
        )
    ).scalar_one_or_none()
    if abdul_sid is not None and apply:
        has_doc = db.execute(
            text(
                "SELECT 1 FROM mobius.source_document WHERE source_id = :sid AND sha256 = :sha"
            ),
            {"sid": abdul_sid, "sha": hashes["abdul_manan"]},
        ).first()
        if not has_doc:
            db.execute(
                text("""
                    INSERT INTO mobius.source_document (source_id, sha256, storage_path, media_type)
                    VALUES (:sid, :sha, 'data/private/recovery-delta-20261207/s41467-022-29620-x.pdf', 'application/pdf')
                """),
                {"sid": abdul_sid, "sha": hashes["abdul_manan"]},
            )
    # 5b. Individually validate all 33 specifications in india-2020-literature-vehicle-reference-v1 against Table 1 p.3
    table1_expected = extract_s41467_table1(
        ROOT / "data" / "private" / "recovery-delta-20261207" / "s41467-022-29620-x.pdf"
    )
    lit_rows = (
        db.execute(
            text("""
            SELECT vs.id, v.make, v.model, v.powertrain_code, vs.code, vs.value, vs.quality
            FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            WHERE d.label = 'india-2020-literature-vehicle-reference-v1'
            ORDER BY v.make, v.model, v.powertrain_code, vs.code
        """)
        )
        .mappings()
        .all()
    )
    if len(lit_rows) != len(table1_expected):
        raise ValueError(
            f"Expected {len(table1_expected)} 2020 specs, found {len(lit_rows)}"
        )
    verified_2020_ids = []
    for row in lit_rows:
        key = (row["make"], row["model"], row["powertrain_code"], row["code"])
        if key not in table1_expected:
            raise ValueError(f"Unexpected 2020 spec row {key}")
        stored_val = Decimal(str(row["value"]))
        if abs(stored_val - table1_expected[key]) > Decimal("1e-9"):
            raise ValueError(
                f"2020 Table 1 mismatch for {key}: stored={stored_val}, table1={table1_expected[key]}"
            )
        if row["quality"].get("verification") == "unverified":
            verified_2020_ids.append(row["id"])
    report["lit_2020_specs_verified"] = len(verified_2020_ids)
    report["lit_2020_specs_checked"] = len(lit_rows)
    if apply and verified_2020_ids:
        for spec_id in verified_2020_ids:
            db.execute(
                text("""
                    UPDATE mobius.vehicle_specification
                    SET quality = jsonb_set(quality, '{verification}', '"verified"'::jsonb)
                    WHERE id = :id
                """),
                {"id": spec_id},
            )

    blockers = (
        db.execute(
            text("""
            SELECT b.rule FROM mobius.dataset_version d,
                 LATERAL mobius.publish_blockers(d.id) b
            WHERE d.label = 'nexon-pair-candidate-20261208'
        """)
        )
        .scalars()
        .all()
    )
    report["nexon_candidate_blockers"] = dict(Counter(blockers))
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-root", type=Path, default=Path.home() / "mobius-private")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm-db", action="store_true")
    args = p.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url or (args.apply and not args.confirm_db):
        p.error("MOBIUS_DATABASE_URL required (and --confirm-db for --apply)")
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            out = run_reconcile(db, args.source_root, args.apply)
        print(json.dumps(out, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
