#!/usr/bin/env python3
"""Guarded per-record verification of 62 Batch-02 PDF records (+ 2 Batch-01 Dzire checks).

Verifies exact PDF digests (SHA-256), page counts, anchored page/table/row extractions,
exact units, reproducible Decimal derivations, applicability, and scientific boundaries
for ``research-reference-253-20261207`` against local PDFs under
``MOBIUS_PRIVATE_DIR`` (default ``~/mobius-private``) and ``data/private``.

Unsupported verification claims (e.g. unitless JK tyre content-declaration tables and
Dzire combined MT/AMT kerb weight ranges assigned to an MT-only family scope) are
restored to ``unverified`` through an auditable corrective transaction preserving
original observations and previous review history in ``mobius.audit_log`` and
``mobius.correction``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import psycopg

VERSION_LABEL = "research-reference-253-20261207"
REVIEWER = "Udarsh (Track 3 Guarded PDF Audit v2)"
CORRECTION_CODE = "AUDIT-2026-BATCH02-01"
SIX_DP = Decimal("0.000001")
REPO = Path(__file__).resolve().parents[1]


def default_private_dir() -> Path:
    return Path(
        os.environ.get("MOBIUS_PRIVATE_DIR") or (Path.home() / "mobius-private")
    )


def resolve_spec_pdf_path(
    raw_path: Path | str, private_dir: Path | None = None
) -> Path:
    pdir = private_dir or default_private_dir()
    s = str(raw_path).replace("\\\\", "/").replace("\\", "/")
    for prefix in ("private://", "private:/"):
        if s.startswith(prefix):
            return pdir / s.removeprefix(prefix)
    for prefix in ("repo://", "repo:/"):
        if s.startswith(prefix):
            return REPO / s.removeprefix(prefix)
    return Path(raw_path)


@dataclass(frozen=True)
class SourceSpec:
    source_key: str
    citation_key: str
    pdf_path: Path
    expected_sha256: str
    expected_pages: int
    expected_total_records: int
    identity_marker: str
    identity_page: int


SOURCE_SPECS: dict[str, SourceSpec] = {
    "icct": SourceSpec(
        source_key="icct",
        citation_key="local-ref-35054bd49c82c269b2d5ed8f",
        pdf_path=Path("private://batch02_pdfs/icct.pdf"),
        expected_sha256="8bea61713d49c9884fc80c11d5ad934f928f378d29274d3dce58872beb276713",
        expected_pages=30,
        expected_total_records=24,
        identity_marker="COMPARING LIFE-CYCLE GHG EMISSIONS FROM COMBUSTION AND ELECTRIC HDVS IN INDIA",
        identity_page=9,
    ),
    "rubber_kerala": SourceSpec(
        source_key="rubber_kerala",
        citation_key="local-ref-e046216cd0d88626cf588800",
        pdf_path=Path("private://batch02_pdfs/rubber_kerala.pdf"),
        expected_sha256="17c04626d33178b6fa6ad515328743174aaad5972e4dc0e1e1eef8994cb94cdf",
        expected_pages=7,
        expected_total_records=15,
        identity_marker="Natural rubber: a renewable industrial raw",
        identity_page=1,
    ),
    "jk_truck": SourceSpec(
        source_key="jk_truck",
        citation_key="local-ref-ab6b4cc2e6028bc3631108e1",
        pdf_path=Path("private://batch02_pdfs/jk_truck.pdf"),
        expected_sha256="204b16b738e4b389930e5663035af8d86b8e9b9cd80ab2dd6fa0616416319eee",
        expected_pages=11,
        expected_total_records=9,
        identity_marker="295/80R22.5_JUL1_16PR_TL_E",
        identity_page=4,
    ),
    "jk_bus": SourceSpec(
        source_key="jk_bus",
        citation_key="local-ref-eee096c1d1d4a394ec27b439",
        pdf_path=Path("private://batch02_pdfs/jk_bus.pdf"),
        expected_sha256="33b66abb6223ff9082dbbccc1e94937f492a7be6b5bd31bd3586e663a10ce290",
        expected_pages=11,
        expected_total_records=9,
        identity_marker="235/75R17.5 JUH5 ALL STEEL 14PR",
        identity_page=4,
    ),
    "jk_ux": SourceSpec(
        source_key="jk_ux",
        citation_key="local-ref-fe4ae9367867968c426cdc86",
        pdf_path=Path(
            "repo://data/private/track13-provider-integration-20261207/"
            "source_documents/JK_UX_ROYALE_EPD_2026.pdf"
        ),
        expected_sha256="235548b4e8ed9f45ea8e836f87c1013f78273ba8d68ce453bcae2a41b62fe635",
        expected_pages=11,
        expected_total_records=3,
        identity_marker="215/55R18 UX Royale",
        identity_page=4,
    ),
    "dzire": SourceSpec(
        source_key="dzire",
        citation_key="local-ref-8e651c1d1028d80f5121c956",
        pdf_path=Path("private://batch01/dzire.pdf"),
        expected_sha256="18d02a096869c6643d9dac38da32179ae6d102072bfbd32ce9e3e0809a2fe418",
        expected_pages=6,
        expected_total_records=4,
        identity_marker="Z12E with ISS",
        identity_page=5,
    ),
}


@dataclass(frozen=True)
class ExpectedRecordSpec:
    source_key: str
    bundle_id: str
    record_id: str
    expected_locator: str
    expected_unit: str
    expected_scope: str
    expected_powertrain: str | None
    expected_field: str
    applicability: str
    scientific_boundary: str
    transformation: str
    tolerance: Decimal = Decimal(0)
    allow_already_verified_batch01: bool = False


@dataclass(frozen=True)
class DbParameterRecord:
    parameter_id: str
    code: str
    citation_key: str
    bundle_id: str
    record_id: str
    scope: str
    powertrain: str | None
    field: str
    stored_value: Decimal
    stored_unit: str
    stored_locator: str
    current_verification: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    assumption_note: str | None
    observation_id: int | None = None
    observation_verification: str | None = None


@dataclass(frozen=True)
class ExtractedObservation:
    source_value: str
    source_unit: str
    computed_value: Decimal | None
    computed_unit: str
    locator_verified: str
    transformation: str
    failure_reason: str | None = None


@dataclass(frozen=True)
class VerificationDecision:
    record_id: str
    bundle_id: str
    citation_key: str
    code: str
    pinned_sha256: str
    locator: str
    source_value: str | None
    source_unit: str | None
    stored_value: str
    stored_unit: str
    transformation: str
    applicability: str
    scientific_boundary: str
    target_verification: str  # 'verified' | 'unverified'
    changed: bool
    reason: str


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_pages(
    spec: SourceSpec, private_dir: Path | None = None
) -> tuple[str, list[str]]:
    """Verify PDF existence, page count, SHA-256, and extract per-page layout text."""
    resolved_path = resolve_spec_pdf_path(spec.pdf_path, private_dir)
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Missing PDF for {spec.source_key}: {resolved_path}")

    actual_sha = sha256_file(resolved_path)
    if actual_sha != spec.expected_sha256:
        raise ValueError(
            f"SHA-256 mismatch for {resolved_path}: got {actual_sha}, expected {spec.expected_sha256}"
        )

    info = subprocess.run(
        ["pdfinfo", str(resolved_path)], capture_output=True, text=True, check=True
    ).stdout
    pages_line = next(
        (line for line in info.splitlines() if line.startswith("Pages:")), None
    )
    if not pages_line:
        raise ValueError(f"Missing Pages header in pdfinfo output for {resolved_path}")
    actual_pages = int(pages_line.split(":", 1)[1].strip())
    if actual_pages != spec.expected_pages:
        raise ValueError(
            f"Page count mismatch for {resolved_path}: got {actual_pages}, expected {spec.expected_pages}"
        )

    txt = subprocess.run(
        ["pdftotext", "-layout", str(resolved_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pages = txt.split("\f")
    if len(pages) < spec.expected_pages:
        raise ValueError(
            f"Extracted page splits ({len(pages)}) < expected pages ({spec.expected_pages}) for {resolved_path}"
        )
    identity_text = pages[spec.identity_page - 1]
    if spec.identity_marker not in identity_text:
        raise ValueError(
            f"Document identity marker {spec.identity_marker!r} missing on PDF page {spec.identity_page}"
        )
    return actual_sha, pages[: spec.expected_pages]


def _normalize_unit(unit: str) -> str:
    return re.sub(r"\s+", " ", unit.strip()).replace("/100 km", "/100km")


def _dec(raw: str) -> Decimal:
    return Decimal(raw.replace(",", "").strip())


def _require_match(
    pattern: str, text: str, label: str, flags: int = 0
) -> re.Match[str]:
    match = re.search(pattern, text, flags)
    if not match:
        raise ValueError(f"Anchored pattern not found for {label}: {pattern!r}")
    return match


# ---------------------------------------------------------------------------
# Anchored per-source PDF extractors
# ---------------------------------------------------------------------------


def extract_icct_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    """Extract all 24 ICCT HDV LCA records strictly from Tables 1, 3, and 4."""
    p9 = pages[8]  # printed p.4 Table 1
    p11 = pages[10]  # printed p.6 Table 3
    p12 = pages[11]  # printed p.7 Table 4

    if "Table 1" not in p9 or "Vehicles studied." not in p9:
        raise ValueError("ICCT p.9 does not contain Table 1 header")
    if "Table 3" not in p11 or "Summary of assumptions and data sources" not in p11:
        raise ValueError("ICCT p.11 does not contain Table 3 header")
    if "Table 4" not in p12 or "Fuel and energy consumption figures used." not in p12:
        raise ValueError("ICCT p.12 does not contain Table 4 header")

    _require_match(
        r"Rigid truck\s+Tractor-trailer\s+Urban bus", p9, "ICCT Table 1 columns"
    )
    annual = _require_match(
        r"Annual VKT \(in kms\)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", p9, "ICCT Annual VKT"
    )
    lifetime = _require_match(
        r"Lifetime \(in years\)\s+(\d+)\s+(\d+)\s+(\d+)", p9, "ICCT Lifetime"
    )

    _require_match(
        r"Parameter\s+Vehicle category\s+2023\s+2030", p11, "ICCT Table 3 columns"
    )
    unladen_12 = _require_match(
        r"12 t truck\s+([\d,]+)\s+[\d,]+", p11, "ICCT 12t unladen"
    )
    unladen_55 = _require_match(
        r"Unladen weight \(kg\)\s+55 t tractor-trailer\s+([\d,]+)\s+[\d,]+",
        p11,
        "ICCT 55t unladen",
    )
    unladen_bus = _require_match(
        r"Urban bus\s+([\d,]+)\s+[\d,]+", p11, "ICCT bus unladen"
    )

    # Match strictly between Battery energy density row and Urban bus battery row (above Hydrogen tank)
    bat_block = _require_match(
        r"Battery energy.*?\n(.*?Urban bus\s+[\d.]+\s+[\d.]+)",
        p11,
        "ICCT battery block",
        flags=re.DOTALL,
    ).group(1)
    if "Battery capacity" not in bat_block or "Hydrogen tank" in bat_block:
        raise ValueError("ICCT Battery capacity block boundary check failed")
    bat_12 = _require_match(
        r"12 t truck\s+([\d.]+)\s+[\d.]+", bat_block, "ICCT 12t bat"
    )
    bat_55 = _require_match(
        r"Battery capacity.*?55 t tractor-trailer\s+([\d.]+)\s+[\d.]+",
        bat_block,
        "ICCT 55t bat",
        flags=re.DOTALL,
    )
    bat_bus = _require_match(
        r"Urban bus\s+([\d.]+)\s+[\d.]+", bat_block, "ICCT bus bat"
    )

    _require_match(r"Powertrain\s+2023\s+2030\s+Unit", p12, "ICCT Table 4 header")
    table4_body = _require_match(
        r"Powertrain\s+2023\s+2030\s+Unit.*?\n(.*?)We assume a lifetime age",
        p12,
        "ICCT Table 4 body",
        flags=re.DOTALL,
    ).group(1)
    # Split Table 4 cleanly after each vehicle group's terminating FCEV row & footnote line
    fcev_ends = [
        m.end()
        for m in re.finditer(
            r"FCEV\s+[\d.]+\s+[\d.]+\s+kg/100 km.*?\n[^\n]*et al\.\s*\(2021\)",
            table4_body,
            flags=re.DOTALL,
        )
    ]
    if len(fcev_ends) != 3:
        raise ValueError(
            f"Expected 3 vehicle blocks in ICCT Table 4, found {len(fcev_ends)}"
        )
    t12_block = table4_body[: fcev_ends[0]]
    t55_block = table4_body[fcev_ends[0] : fcev_ends[1]]
    tbus_block = table4_body[fcev_ends[1] : fcev_ends[2]]
    if (
        "12 t truck" not in t12_block
        or "55 t tractor-" not in t55_block
        or "Urban bus" not in tbus_block
    ):
        raise ValueError(
            "ICCT Table 4 vehicle group markers did not align to the 3 extracted blocks"
        )

    def _fe_row(block: str, label: str, unit_pat: str) -> tuple[str, str]:
        m = _require_match(
            rf"{label}\s+([\d.]+)\s+[\d.]+\s+({unit_pat})",
            block,
            f"ICCT Table 4 {label}",
        )
        return m.group(1), m.group(2)

    d12, d12_u = _fe_row(t12_block, r"Diesel \+ biofuels", r"L/100 km")
    c12, c12_u = _fe_row(t12_block, r"CNG \+ biogas", r"kg/100 km")
    b12, b12_u = _fe_row(t12_block, r"BEV", r"kWh/100 km")
    f12, f12_u = _fe_row(t12_block, r"FCEV", r"kg/100 km")

    d55, d55_u = _fe_row(t55_block, r"Diesel \+ biofuels", r"L/100 km")
    l55, l55_u = _fe_row(t55_block, r"LNG \+ biogas", r"kg/100 km")
    b55, b55_u = _fe_row(t55_block, r"BEV", r"kWh/100 km")
    f55, f55_u = _fe_row(t55_block, r"FCEV", r"kg/100 km")

    dbus, dbus_u = _fe_row(tbus_block, r"Diesel \+ biofuels", r"L/100 km")
    cbus, cbus_u = _fe_row(tbus_block, r"CNG \+ biogas", r"kg/100 km")
    bbus, bbus_u = _fe_row(tbus_block, r"BEV", r"kWh/100 km")
    fbus, fbus_u = _fe_row(tbus_block, r"FCEV", r"kg/100 km")

    def _obs(val: str, src_u: str, norm_u: str, loc: str) -> ExtractedObservation:
        return ExtractedObservation(
            source_value=val,
            source_unit=src_u,
            computed_value=_dec(val),
            computed_unit=norm_u,
            locator_verified=loc,
            transformation="direct_table_transcription",
        )

    return {
        "R0111": _obs(unladen_12.group(1), "kg", "kg", "printed p.6 Table 3"),
        "R0112": _obs(bat_12.group(1), "kWh", "kWh", "printed p.6 Table 3"),
        "R0113": _obs(annual.group(1), "kms", "km/year", "printed p.4 Table 1"),
        "R0114": _obs(lifetime.group(1), "years", "year", "printed p.4 Table 1"),
        "R0115": _obs(d12, d12_u, "L/100km", "printed p.7 Table 4"),
        "R0116": _obs(c12, c12_u, "kg/100km", "printed p.7 Table 4"),
        "R0117": _obs(b12, b12_u, "kWh/100km", "printed p.7 Table 4"),
        "R0118": _obs(f12, f12_u, "kg/100km", "printed p.7 Table 4"),
        "R0119": _obs(unladen_55.group(1), "kg", "kg", "printed p.6 Table 3"),
        "R0120": _obs(bat_55.group(1), "kWh", "kWh", "printed p.6 Table 3"),
        "R0121": _obs(annual.group(2), "kms", "km/year", "printed p.4 Table 1"),
        "R0122": _obs(lifetime.group(2), "years", "year", "printed p.4 Table 1"),
        "R0123": _obs(d55, d55_u, "L/100km", "printed p.7 Table 4"),
        "R0124": _obs(l55, l55_u, "kg/100km", "printed p.7 Table 4"),
        "R0125": _obs(b55, b55_u, "kWh/100km", "printed p.7 Table 4"),
        "R0126": _obs(f55, f55_u, "kg/100km", "printed p.7 Table 4"),
        "R0127": _obs(unladen_bus.group(1), "kg", "kg", "printed p.6 Table 3"),
        "R0128": _obs(bat_bus.group(1), "kWh", "kWh", "printed p.6 Table 3"),
        "R0129": _obs(annual.group(3), "kms", "km/year", "printed p.4 Table 1"),
        "R0130": _obs(lifetime.group(3), "years", "year", "printed p.4 Table 1"),
        "R0131": _obs(dbus, dbus_u, "L/100km", "printed p.7 Table 4"),
        "R0132": _obs(cbus, cbus_u, "kg/100km", "printed p.7 Table 4"),
        "R0133": _obs(bbus, bbus_u, "kWh/100km", "printed p.7 Table 4"),
        "R0134": _obs(fbus, fbus_u, "kg/100km", "printed p.7 Table 4"),
    }


def _uncolumn_page(page: str) -> str:
    """Linearize 2-column -layout PDF pages into left column then right column."""
    left: list[str] = []
    right: list[str] = []
    for line in page.splitlines():
        if len(line) > 70:
            m = re.search(r" {6,}", line[35:])
            if m:
                left.append(line[: 35 + m.start()].rstrip())
                right.append(line[35 + m.end() :].rstrip())
                continue
        left.append(line)
    return "\n".join([*left, "", *right])


def extract_rubber_kerala_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    """Extract all 15 Kerala natural rubber records and recompute gross totals."""
    p1 = _uncolumn_page(pages[0])  # printed p.374
    p4 = _uncolumn_page(pages[3])  # printed p.377
    p5 = pages[4]  # printed p.378 Table 7

    econ_m = _require_match(
        r"economic lifecycle of\s+(\d+)\s+years", p1, "Rubber economic life"
    )
    farm_m = _require_match(
        r"added up to\s+([\d.]+)\s+MT of carbon dioxide per ha",
        p1,
        "Rubber farming CO2",
    )
    seq_m = _require_match(
        r"sequestered during the entire lifecycle of the plantation\s+was as high as\s+(\d+)\s+MT CO2",
        p1,
        "Rubber sequestration",
    )
    prod_m = _require_match(
        r"period of\s+(\d+)\s+years or a lifecycle\s+yield of\s+(\d+)\s+MT",
        p4,
        "Rubber productive life and yield",
    )

    _require_match(r"Table 7\.\s+Energy consumption", p5, "Rubber Table 7 header")
    _require_match(
        r"kg CO2 emitted per kg\s+.*?processed rubber/cenex",
        p5,
        "Rubber Table 7 unit",
        flags=re.DOTALL,
    )
    rss_m = _require_match(
        r"Sheet rubber\s+[\d.–-]+\s+\S+\s+[\d.–-]+\s+([\d.]+)[–-]([\d.]+)",
        p5,
        "RSS Table 7",
    )
    tsr_m = _require_match(
        r"TSR\s+[\d.–-]+\s+[\d.–-]+\s+[\d.–-]+\s+([\d.]+)[–-]([\d.]+)",
        p5,
        "TSR Table 7",
    )
    cnx_m = _require_match(
        r"Cenex\s+[–-]+\s+[–-]+\s+[\d.–-]+\s+([\d.]+)[–-]([\d.]+)", p5, "Cenex Table 7"
    )

    farming = _dec(farm_m.group(1))
    yield_t = _dec(prod_m.group(2))
    farming_per_kg = farming / yield_t  # t CO2 / t dry rubber == kg CO2 / kg dry rubber
    rss_low, rss_high = _dec(rss_m.group(1)), _dec(rss_m.group(2))
    tsr_low, tsr_high = _dec(tsr_m.group(1)), _dec(tsr_m.group(2))
    _cnx_low, _cnx_high = _dec(cnx_m.group(1)), _dec(cnx_m.group(2))

    def _direct(val: str, src_u: str, norm_u: str, loc: str) -> ExtractedObservation:
        return ExtractedObservation(
            source_value=val,
            source_unit=src_u,
            computed_value=_dec(val),
            computed_unit=norm_u,
            locator_verified=loc,
            transformation="direct_text_or_table_transcription",
        )

    def _gross(proc: Decimal, name: str) -> ExtractedObservation:
        gross = (farming_per_kg + proc).quantize(SIX_DP, rounding=ROUND_HALF_UP)
        return ExtractedObservation(
            source_value=f"{farming}/{yield_t} + {proc}",
            source_unit="t CO2/ha / t dry rubber/ha + kg CO2/kg",
            computed_value=gross,
            computed_unit="kg CO2/kg dry rubber",
            locator_verified="pp.374,377–378",
            transformation=f"({farming}/{yield_t}) + {proc} = {gross} ({name})",
        )

    return {
        "D2-019": _direct(econ_m.group(1), "years", "year", "p.374"),
        "D2-020": _direct(prod_m.group(1), "years", "year", "p.377"),
        "D2-021": _direct(
            prod_m.group(2), "MT (per 1 ha plantation)", "t dry rubber/ha", "p.377"
        ),
        "D2-022": _direct(farm_m.group(1), "MT CO2/ha", "t CO2/ha", "p.374 abstract"),
        "D2-023": _direct(rss_m.group(1), "kg CO2/kg", "kg CO2/kg", "p.378 Table 7"),
        "D2-024": _direct(rss_m.group(2), "kg CO2/kg", "kg CO2/kg", "p.378 Table 7"),
        "D2-025": _direct(tsr_m.group(1), "kg CO2/kg", "kg CO2/kg", "p.378 Table 7"),
        "D2-026": _direct(tsr_m.group(2), "kg CO2/kg", "kg CO2/kg", "p.378 Table 7"),
        "D2-027": _direct(
            cnx_m.group(1), "kg CO2/kg cenex", "kg CO2/kg cenex", "p.378 Table 7"
        ),
        "D2-028": _direct(
            cnx_m.group(2), "kg CO2/kg cenex", "kg CO2/kg cenex", "p.378 Table 7"
        ),
        "D2-029": _direct(
            seq_m.group(1), "MT CO2 (per 1 ha plantation)", "t CO2/ha", "p.374 abstract"
        ),
        "D2-030": _gross(rss_low, "RSS_low"),
        "D2-031": _gross(rss_high, "RSS_high"),
        "D2-032": _gross(tsr_low, "TSR_low"),
        "D2-033": _gross(tsr_high, "TSR_high"),
    }


def _extract_jk_epd_common(
    pages: list[str],
    product_marker: str,
    rec_ids: dict[str, str],
) -> dict[str, ExtractedObservation]:
    """Extract and recompute JK Tyre EPD indicators; fail-close Content Declaration units."""
    p4, p5, p7, p8 = pages[3], pages[4], pages[6], pages[7]
    if product_marker not in p4 or product_marker not in p7:
        raise ValueError(
            f"JK EPD product marker {product_marker!r} missing on p.4 or p.7"
        )

    mass_m = _require_match(
        r"Tyre mass:\s*([\d.]+)\s*kg", p4, f"{product_marker} tyre mass"
    )
    fu_m = _require_match(
        r"Functional unit / declared unit:\s*1 Tyre driven 1,000km,\s*([\d.]+)\s*per tyre",
        p5,
        f"{product_marker} FU",
    )
    _require_match(
        r"Results per FU/DU.*?A1\s+A2\s+A3",
        p8,
        f"{product_marker} p.8 Results per FU/DU table header",
        flags=re.DOTALL,
    )
    # Robust line-anchored GWP A1, A2, A3 extraction across split/inline layouts
    gwp_section = _require_match(
        r"Global warming(.*?)Acidification",
        p8,
        f"{product_marker} GWP block",
        flags=re.DOTALL,
    ).group(1)
    sci_vals = re.findall(r"\b\d\.\d+E[+-]\d+\b", gwp_section)
    if len(sci_vals) < 7 or "kg CO2" not in gwp_section:
        raise ValueError(
            f"Unexpected GWP row format on p.8 for {product_marker}: {gwp_section!r}"
        )
    a1_str, a2_str, a3_str = sci_vals[0], sci_vals[1], sci_vals[2]

    mass = _dec(mass_m.group(1))
    fu = _dec(fu_m.group(1))
    a1, a2, a3 = _dec(a1_str), _dec(a2_str), _dec(a3_str)
    a1_a3_fu = a1 + a2 + a3
    per_tyre = a1_a3_fu / fu
    per_kg = (per_tyre / mass).quantize(SIX_DP, rounding=ROUND_HALF_UP)

    out: dict[str, ExtractedObservation] = {}
    if "tyre_mass" in rec_ids:
        out[rec_ids["tyre_mass"]] = ExtractedObservation(
            mass_m.group(1),
            "kg",
            mass,
            "kg/tyre",
            "PDF p.4",
            "direct_text_transcription",
        )
    if "fu" in rec_ids:
        out[rec_ids["fu"]] = ExtractedObservation(
            fu_m.group(1),
            "per tyre (1 Tyre driven 1,000km)",
            fu,
            "tyre/1000 tyre-km",
            "PDF p.5",
            "direct_text_transcription",
        )
    if "gwp_a1" in rec_ids:
        out[rec_ids["gwp_a1"]] = ExtractedObservation(
            a1_str,
            "kg CO2 eq./FU",
            a1,
            "kg CO2e/1000 tyre-km",
            "PDF p.8 GWP row",
            "scientific_notation_exact",
        )
    if "gwp_a2" in rec_ids:
        out[rec_ids["gwp_a2"]] = ExtractedObservation(
            a2_str,
            "kg CO2 eq./FU",
            a2,
            "kg CO2e/1000 tyre-km",
            "PDF p.8 GWP row",
            "scientific_notation_exact",
        )
    if "gwp_a3" in rec_ids:
        out[rec_ids["gwp_a3"]] = ExtractedObservation(
            a3_str,
            "kg CO2 eq./FU",
            a3,
            "kg CO2e/1000 tyre-km",
            "PDF p.8 GWP row",
            "scientific_notation_exact",
        )
    if "per_fu" in rec_ids:
        out[rec_ids["per_fu"]] = ExtractedObservation(
            f"{a1_str}+{a2_str}+{a3_str}",
            "kg CO2 eq./FU",
            a1_a3_fu,
            "kg CO2e/FU",
            "PDF pp 5 and 8",
            f"A1+A2+A3 = {a1}+{a2}+{a3} = {a1_a3_fu}",
        )
    if "per_tyre" in rec_ids:
        out[rec_ids["per_tyre"]] = ExtractedObservation(
            f"({a1}+{a2}+{a3})/{fu}",
            "kg CO2 eq./tyre",
            per_tyre,
            "kg CO2e/tyre" if "D2-" in rec_ids["per_tyre"] else "kg CO2e/item",
            "PDF pp.5,8" if "D2-" in rec_ids["per_tyre"] else "PDF pp 4,5,8",
            f"({a1}+{a2}+{a3})/{fu} = {per_tyre}",
        )
    if "per_kg" in rec_ids:
        out[rec_ids["per_kg"]] = ExtractedObservation(
            f"{per_tyre}/{mass}",
            "kg CO2 eq./kg",
            per_kg,
            "kg CO2e/kg",
            "PDF pp.4,5,8" if "D2-" in rec_ids["per_kg"] else "PDF pp 4,5,8",
            f"(({a1}+{a2}+{a3})/{fu})/{mass} = {per_kg}",
        )

    # Content declaration table audit on p.7 (expected failure when unit column header is missing & closure fails)
    if "content_sum" in rec_ids or "content_diff" in rec_ids:
        content_block = _require_match(
            r"Content declaration(.*?)Packaging:",
            p7,
            f"{product_marker} content table",
            flags=re.DOTALL,
        ).group(1)
        _require_match(
            r"Materials\s+Weight\s+%", content_block, f"{product_marker} content header"
        )
        # Check whether the Weight header actually declares any unit (it does NOT in these EPDs)
        has_weight_unit = bool(
            re.search(r"Weight\s*\((?:kg|g|%)\)", content_block, re.IGNORECASE)
        )
        mat_rows = re.findall(
            r"(?:Synthetic rubber|Natural rubber|Steel|Carbon black|Silica|Other materials \(chemicals\))\s+([\d.]+)\s+([\d.]+)%",
            content_block,
        )
        if len(mat_rows) != 6:
            raise ValueError(
                f"Expected 6 material rows in {product_marker} p.7 content table, found {len(mat_rows)}"
            )
        raw_sum = sum(_dec(w) for w, _pct in mat_rows)
        diff = mass - raw_sum
        fail_reason = (
            f"REJECTED: p.7 Content declaration table column 'Weight' declares NO unit "
            f"(has_weight_unit={has_weight_unit}) and summed component weight {raw_sum} does not "
            f"reconcile to p.4 declared tyre mass {mass} kg (unexplained gap {diff}); "
            f"stored unit 'kg (assuming weight column kg)' is an unverified assumption."
        )
        if "content_sum" in rec_ids:
            out[rec_ids["content_sum"]] = ExtractedObservation(
                str(raw_sum),
                "UNDECLARED_UNIT",
                raw_sum,
                "kg (assuming weight column kg)",
                "PDF p.7 content table",
                f"sum({','.join(w for w, _ in mat_rows)}) = {raw_sum}",
                failure_reason=fail_reason,
            )
        if "content_diff" in rec_ids:
            out[rec_ids["content_diff"]] = ExtractedObservation(
                str(diff),
                "UNDECLARED_UNIT",
                diff,
                "kg (assuming weight column kg)",
                "PDF pp.4,7",
                f"{mass} - {raw_sum} = {diff}",
                failure_reason=fail_reason,
            )
    return out


def extract_jk_truck_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    return _extract_jk_epd_common(
        pages,
        "295/80R22.5_JUL1_16PR_TL_E",
        {
            "tyre_mass": "D2-001",
            "fu": "D2-002",
            "gwp_a1": "D2-003",
            "gwp_a2": "D2-004",
            "gwp_a3": "D2-005",
            "per_tyre": "D2-006",
            "per_kg": "D2-007",
            "content_sum": "D2-008",
            "content_diff": "D2-009",
        },
    )


def extract_jk_bus_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    return _extract_jk_epd_common(
        pages,
        "235/75R17.5 JUH5 ALL STEEL 14PR",
        {
            "tyre_mass": "D2-010",
            "fu": "D2-011",
            "gwp_a1": "D2-012",
            "gwp_a2": "D2-013",
            "gwp_a3": "D2-014",
            "per_tyre": "D2-015",
            "per_kg": "D2-016",
            "content_sum": "D2-017",
            "content_diff": "D2-018",
        },
    )


def extract_jk_ux_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    return _extract_jk_epd_common(
        pages,
        "215/55R18 UX Royale",
        {
            "per_fu": "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-fu",
            "per_tyre": "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-tyre",
            "per_kg": "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-kg",
        },
    )


def extract_dzire_records(pages: list[str]) -> dict[str, ExtractedObservation]:
    """Extract Maruti Dzire p.5 Petrol specs; reject combined MT/AMT kerb weight under MT-only scope."""
    p5 = pages[4]
    _require_match(r"SPECIFICATION SHEET\s+PETROL\s+CNG", p5, "Dzire spec table header")
    _require_match(
        r"LXI MT, VXI MT/AMT,.*?VARIANTS.*?ZXI MT / AMT, ZXI\+ MT/AMT",
        p5,
        "Dzire combined Petrol MT/AMT variants block",
        flags=re.DOTALL,
    )
    kerb_m = _require_match(
        r"Kerb Weight \(kg\)\s+(\d+)-(\d+)\s+\d+-\d+", p5, "Dzire Kerb Weight"
    )
    gvw_m = _require_match(
        r"Gross Vehicle Weight \(kg\)\s+(\d+)\s+\d+", p5, "Dzire GVW"
    )
    fe_m = _require_match(
        r"Emission Type\s+BS VI.*?([\d.]+)\s+km/l \(MT\) & [\d.]+\s+km/l \(AMT\).*?Fuel Tank Capacity",
        p5,
        "Dzire Petrol MT FE",
        flags=re.DOTALL,
    )

    kerb_reason = (
        "REJECTED: PDF p.5 lists Petrol Kerb Weight '920-960 kg' across combined "
        "MT and AMT variants ('LXI MT, VXI MT/AMT, ZXI MT / AMT, ZXI+ MT/AMT') without isolating "
        "MT trims; assigning this combined range to scope 'Dzire petrol MT family' violates exact-variant applicability."
    )
    return {
        "R0147": ExtractedObservation(
            kerb_m.group(1),
            "kg (MT+AMT combined)",
            _dec(kerb_m.group(1)),
            "kg",
            "PDF p.5 technical specs",
            "direct_table_transcription",
            failure_reason=kerb_reason,
        ),
        "R0148": ExtractedObservation(
            kerb_m.group(2),
            "kg (MT+AMT combined)",
            _dec(kerb_m.group(2)),
            "kg",
            "PDF p.5 technical specs",
            "direct_table_transcription",
            failure_reason=kerb_reason,
        ),
        "R0149": ExtractedObservation(
            fe_m.group(1),
            "km/l (MT)",
            _dec(fe_m.group(1)),
            "km/L",
            "PDF p.5 technical specs",
            "direct_table_transcription",
        ),
        "R0150": ExtractedObservation(
            gvw_m.group(1),
            "kg",
            _dec(gvw_m.group(1)),
            "kg",
            "PDF p.5 technical specs",
            "direct_table_transcription",
        ),
    }


EXTRACTORS: dict[str, Callable[[list[str]], dict[str, ExtractedObservation]]] = {
    "icct": extract_icct_records,
    "rubber_kerala": extract_rubber_kerala_records,
    "jk_truck": extract_jk_truck_records,
    "jk_bus": extract_jk_bus_records,
    "jk_ux": extract_jk_ux_records,
    "dzire": extract_dzire_records,
}


def build_expected_manifest() -> dict[tuple[str, str], ExpectedRecordSpec]:
    """Explicit expected manifest for all 64 rows across the 6 audited sources."""
    specs: list[ExpectedRecordSpec] = []

    icct_defs = [
        (
            "R0111",
            "printed p.6 Table 3",
            "kg",
            "12t rigid",
            "reference",
            "unladen_reference",
            "ICCT 12t rigid baseline glider+chassis reference",
        ),
        (
            "R0112",
            "printed p.6 Table 3",
            "kWh",
            "12t rigid",
            "BEV",
            "battery_capacity",
            "ICCT 2023 12t rigid BEV modeled 200 km pack",
        ),
        (
            "R0113",
            "printed p.4 Table 1",
            "km/year",
            "12t rigid",
            "scenario",
            "annual_distance",
            "ICCT 12t rigid HDV annual VKT scenario",
        ),
        (
            "R0114",
            "printed p.4 Table 1",
            "year",
            "12t rigid",
            "scenario",
            "lifetime_years",
            "ICCT 12t rigid HDV 15-yr scrappage scenario",
        ),
        (
            "R0115",
            "printed p.7 Table 4",
            "L/100km",
            "12t rigid",
            "ICE_DIESEL",
            "energy_or_fuel_consumption",
            "ICCT 2023 12t Diesel+biofuels simulation",
        ),
        (
            "R0116",
            "printed p.7 Table 4",
            "kg/100km",
            "12t rigid",
            "CNG",
            "energy_or_fuel_consumption",
            "ICCT 2023 12t CNG+biogas simulation",
        ),
        (
            "R0117",
            "printed p.7 Table 4",
            "kWh/100km",
            "12t rigid",
            "BEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 12t BEV simulation",
        ),
        (
            "R0118",
            "printed p.7 Table 4",
            "kg/100km",
            "12t rigid",
            "FCEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 12t FCEV simulation",
        ),
        (
            "R0119",
            "printed p.6 Table 3",
            "kg",
            "55t tractor trailer",
            "reference",
            "unladen_reference",
            "ICCT 55t tractor-trailer unladen reference",
        ),
        (
            "R0120",
            "printed p.6 Table 3",
            "kWh",
            "55t tractor trailer",
            "BEV",
            "battery_capacity",
            "ICCT 2023 55t BEV modeled 270 km pack",
        ),
        (
            "R0121",
            "printed p.4 Table 1",
            "km/year",
            "55t tractor trailer",
            "scenario",
            "annual_distance",
            "ICCT 55t tractor-trailer annual VKT scenario",
        ),
        (
            "R0122",
            "printed p.4 Table 1",
            "year",
            "55t tractor trailer",
            "scenario",
            "lifetime_years",
            "ICCT 55t tractor-trailer 15-yr scenario",
        ),
        (
            "R0123",
            "printed p.7 Table 4",
            "L/100km",
            "55t tractor trailer",
            "ICE_DIESEL",
            "energy_or_fuel_consumption",
            "ICCT 2023 55t Diesel+biofuels simulation",
        ),
        (
            "R0124",
            "printed p.7 Table 4",
            "kg/100km",
            "55t tractor trailer",
            "LNG",
            "energy_or_fuel_consumption",
            "ICCT 2023 55t LNG+biogas simulation",
        ),
        (
            "R0125",
            "printed p.7 Table 4",
            "kWh/100km",
            "55t tractor trailer",
            "BEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 55t BEV simulation",
        ),
        (
            "R0126",
            "printed p.7 Table 4",
            "kg/100km",
            "55t tractor trailer",
            "FCEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 55t FCEV simulation",
        ),
        (
            "R0127",
            "printed p.6 Table 3",
            "kg",
            "urban bus",
            "reference",
            "unladen_reference",
            "ICCT 16t urban bus unladen reference",
        ),
        (
            "R0128",
            "printed p.6 Table 3",
            "kWh",
            "urban bus",
            "BEV",
            "battery_capacity",
            "ICCT 2023 urban bus BEV modeled 200 km pack",
        ),
        (
            "R0129",
            "printed p.4 Table 1",
            "km/year",
            "urban bus",
            "scenario",
            "annual_distance",
            "ICCT urban bus annual VKT scenario",
        ),
        (
            "R0130",
            "printed p.4 Table 1",
            "year",
            "urban bus",
            "scenario",
            "lifetime_years",
            "ICCT urban bus 12-yr lifespan scenario",
        ),
        (
            "R0131",
            "printed p.7 Table 4",
            "L/100km",
            "urban bus",
            "ICE_DIESEL",
            "energy_or_fuel_consumption",
            "ICCT 2023 urban bus Diesel+biofuels simulation",
        ),
        (
            "R0132",
            "printed p.7 Table 4",
            "kg/100km",
            "urban bus",
            "CNG",
            "energy_or_fuel_consumption",
            "ICCT 2023 urban bus CNG+biogas simulation",
        ),
        (
            "R0133",
            "printed p.7 Table 4",
            "kWh/100km",
            "urban bus",
            "BEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 urban bus BEV simulation",
        ),
        (
            "R0134",
            "printed p.7 Table 4",
            "kg/100km",
            "urban bus",
            "FCEV",
            "energy_or_fuel_consumption",
            "ICCT 2023 urban bus FCEV simulation",
        ),
    ]
    for rec_id, loc, unit, scope, pt, field, app in icct_defs:
        specs.append(
            ExpectedRecordSpec(
                source_key="icct",
                bundle_id="all-vehicle-research-v1",
                record_id=rec_id,
                expected_locator=loc,
                expected_unit=unit,
                expected_scope=scope,
                expected_powertrain=pt,
                expected_field=field,
                applicability=app,
                scientific_boundary="ICCT India HDV literature/simulation reference; non-production LDV input",
                transformation="direct_table_transcription",
            )
        )

    rubber_defs = [
        (
            "D2-019",
            "p.374",
            "year",
            "natural rubber",
            "economic_life",
            "Kerala 1 ha natural rubber plantation",
            "7-yr immature + 20-yr mature rotation; non-production reference",
            "direct_text_transcription",
        ),
        (
            "D2-020",
            "p.377",
            "year",
            "natural rubber",
            "productive_life",
            "Kerala 1 ha natural rubber tapping phase",
            "Mature tapping years excluding 7-yr immature phase; non-production reference",
            "direct_text_transcription",
        ),
        (
            "D2-021",
            "p.377",
            "t dry rubber/ha",
            "natural rubber",
            "lifetime_yield",
            "Kerala 1 ha natural rubber lifetime dry rubber yield",
            "20 yrs x 1.5 MT/ha/yr on 1 ha plantation; non-production reference",
            "direct_text_transcription",
        ),
        (
            "D2-022",
            "p.374 abstract",
            "t CO2/ha",
            "natural rubber",
            "farming_emissions",
            "Kerala natural rubber agronomic farming phase",
            "Abstract calls sum CO2 though Tables 4-6 sum CO2 eq.; excludes processing/uptake",
            "direct_text_transcription",
        ),
        (
            "D2-023",
            "p.378 Table 7",
            "kg CO2/kg",
            "natural rubber",
            "RSS_processing_low",
            "Kerala RSS natural rubber processing (firewood+elec lower bound)",
            "Primary processing CO2 only; excludes farming and plantation uptake",
            "direct_table_transcription",
        ),
        (
            "D2-024",
            "p.378 Table 7",
            "kg CO2/kg",
            "natural rubber",
            "RSS_processing_high",
            "Kerala RSS natural rubber processing (firewood+elec upper bound)",
            "Primary processing CO2 only; excludes farming and plantation uptake",
            "direct_table_transcription",
        ),
        (
            "D2-025",
            "p.378 Table 7",
            "kg CO2/kg",
            "natural rubber",
            "TSR_processing_low",
            "Kerala TSR natural rubber processing (lower bound)",
            "Primary processing CO2 only; excludes farming and plantation uptake",
            "direct_table_transcription",
        ),
        (
            "D2-026",
            "p.378 Table 7",
            "kg CO2/kg",
            "natural rubber",
            "TSR_processing_high",
            "Kerala TSR natural rubber processing (upper bound)",
            "Primary processing CO2 only; excludes farming and plantation uptake",
            "direct_table_transcription",
        ),
        (
            "D2-027",
            "p.378 Table 7",
            "kg CO2/kg cenex",
            "natural rubber",
            "cenex_processing_low",
            "Kerala cenex latex processing (lower bound)",
            "Primary processing CO2 only (latex form, per kg cenex)",
            "direct_table_transcription",
        ),
        (
            "D2-028",
            "p.378 Table 7",
            "kg CO2/kg cenex",
            "natural rubber",
            "cenex_processing_high",
            "Kerala cenex latex processing (upper bound)",
            "Primary processing CO2 only (latex form, per kg cenex)",
            "direct_table_transcription",
        ),
        (
            "D2-029",
            "p.374 abstract",
            "t CO2/ha",
            "natural rubber",
            "plantation_sequestration",
            "Kerala 1 ha rubber plantation biomass carbon uptake",
            "Biogenic temporary plantation uptake; excluded from gross emission totals",
            "direct_text_transcription",
        ),
        (
            "D2-030",
            "pp.374,377–378",
            "kg CO2/kg dry rubber",
            "RSS",
            "gross_farming_plus_processing_low",
            "Kerala RSS gross cradle-to-primary-gate factor (low)",
            "Derived gross = 26.5/30 + 0.926; excludes plantation uptake",
            "26.5/30 + 0.926 = 1.809333",
        ),
        (
            "D2-031",
            "pp.374,377–378",
            "kg CO2/kg dry rubber",
            "RSS",
            "gross_farming_plus_processing_high",
            "Kerala RSS gross cradle-to-primary-gate factor (high)",
            "Derived gross = 26.5/30 + 1.388; excludes plantation uptake",
            "26.5/30 + 1.388 = 2.271333",
        ),
        (
            "D2-032",
            "pp.374,377–378",
            "kg CO2/kg dry rubber",
            "TSR",
            "gross_farming_plus_processing_low",
            "Kerala TSR gross cradle-to-primary-gate factor (low)",
            "Derived gross = 26.5/30 + 0.442; excludes plantation uptake",
            "26.5/30 + 0.442 = 1.325333",
        ),
        (
            "D2-033",
            "pp.374,377–378",
            "kg CO2/kg dry rubber",
            "TSR",
            "gross_farming_plus_processing_high",
            "Kerala TSR gross cradle-to-primary-gate factor (high)",
            "Derived gross = 26.5/30 + 0.764; excludes plantation uptake",
            "26.5/30 + 0.764 = 1.647333",
        ),
    ]
    for rec_id, loc, unit, scope, field, app, boundary, trans in rubber_defs:
        specs.append(
            ExpectedRecordSpec(
                source_key="rubber_kerala",
                bundle_id="all-vehicle-research-delta-02",
                record_id=rec_id,
                expected_locator=loc,
                expected_unit=unit,
                expected_scope=scope,
                expected_powertrain=None,
                expected_field=field,
                applicability=app,
                scientific_boundary=boundary,
                transformation=trans,
            )
        )

    jk_heavy = [
        (
            "jk_truck",
            "D2-001",
            "295/80R22.5 JUL1",
            "PDF p.4",
            "kg/tyre",
            "tyre_mass",
            Decimal(0),
            "JK 295/80R22.5 TBR truck tyre declared mass",
            "HDV truck tyre product declaration (p.4); not passenger tyre",
        ),
        (
            "jk_truck",
            "D2-002",
            "295/80R22.5 JUL1",
            "PDF p.5",
            "tyre/1000 tyre-km",
            "tyre_fraction_per_fu",
            Decimal(0),
            "JK 295/80R22.5 EPD functional-unit share",
            "EPD declared unit = 1 tyre driven 1,000 km (p.5)",
        ),
        (
            "jk_truck",
            "D2-003",
            "295/80R22.5 JUL1",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A1",
            Decimal(0),
            "JK 295/80R22.5 EPD raw-material module A1 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A1 module per FU",
        ),
        (
            "jk_truck",
            "D2-004",
            "295/80R22.5 JUL1",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A2",
            Decimal(0),
            "JK 295/80R22.5 EPD inbound transport A2 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A2 module per FU",
        ),
        (
            "jk_truck",
            "D2-005",
            "295/80R22.5 JUL1",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A3",
            Decimal(0),
            "JK 295/80R22.5 EPD manufacturing module A3 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A3 module per FU",
        ),
        (
            "jk_truck",
            "D2-006",
            "295/80R22.5 JUL1",
            "PDF pp.5,8",
            "kg CO2e/tyre",
            "gwp_A1_A3_per_tyre",
            Decimal(0),
            "JK 295/80R22.5 EPD A1-A3 cradle-to-gate GWP per tyre",
            "Derived (A1+A2+A3)/FU; Sphera background; excludes B1/C/D",
        ),
        (
            "jk_truck",
            "D2-007",
            "295/80R22.5 JUL1",
            "PDF pp.4,5,8",
            "kg CO2e/kg",
            "gwp_A1_A3_per_kg",
            Decimal(0),
            "JK 295/80R22.5 EPD A1-A3 GWP per kg tyre mass",
            "Derived per_tyre/58.06 rounded 6 d.p.; Sphera background",
        ),
        (
            "jk_truck",
            "D2-008",
            "295/80R22.5 JUL1",
            "PDF p.7 content table",
            "kg (assuming weight column kg)",
            "content_table_weight_sum",
            Decimal(0),
            "JK 295/80R22.5 EPD content table sum (REJECTED: no column unit)",
            "Fails closure (53.17 vs 58.06 kg) and omits column unit header",
        ),
        (
            "jk_truck",
            "D2-009",
            "295/80R22.5 JUL1",
            "PDF pp.4,7",
            "kg (assuming weight column kg)",
            "content_table_difference",
            Decimal(0),
            "JK 295/80R22.5 EPD content gap (REJECTED: no column unit)",
            "Unreconciled mass gap on unitless p.7 content table",
        ),
        (
            "jk_bus",
            "D2-010",
            "235/75R17.5 JUH5",
            "PDF p.4",
            "kg/tyre",
            "tyre_mass",
            Decimal(0),
            "JK 235/75R17.5 JUH5 bus tyre declared mass",
            "HDV bus tyre product declaration (p.4); not passenger tyre",
        ),
        (
            "jk_bus",
            "D2-011",
            "235/75R17.5 JUH5",
            "PDF p.5",
            "tyre/1000 tyre-km",
            "tyre_fraction_per_fu",
            Decimal(0),
            "JK 235/75R17.5 JUH5 EPD functional-unit share",
            "EPD declared unit = 1 tyre driven 1,000 km (p.5)",
        ),
        (
            "jk_bus",
            "D2-012",
            "235/75R17.5 JUH5",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A1",
            Decimal(0),
            "JK 235/75R17.5 JUH5 EPD raw-material module A1 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A1 module per FU",
        ),
        (
            "jk_bus",
            "D2-013",
            "235/75R17.5 JUH5",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A2",
            Decimal(0),
            "JK 235/75R17.5 JUH5 EPD inbound transport A2 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A2 module per FU",
        ),
        (
            "jk_bus",
            "D2-014",
            "235/75R17.5 JUH5",
            "PDF p.8 GWP row",
            "kg CO2e/1000 tyre-km",
            "gwp_A3",
            Decimal(0),
            "JK 235/75R17.5 JUH5 EPD manufacturing module A3 GWP",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), A3 module per FU",
        ),
        (
            "jk_bus",
            "D2-015",
            "235/75R17.5 JUH5",
            "PDF pp.5,8",
            "kg CO2e/tyre",
            "gwp_A1_A3_per_tyre",
            Decimal("1e-12"),
            "JK 235/75R17.5 JUH5 EPD A1-A3 GWP per tyre",
            "Derived (A1+A2+A3)/FU stored at float64 precision; excludes B1/C/D",
        ),
        (
            "jk_bus",
            "D2-016",
            "235/75R17.5 JUH5",
            "PDF pp.4,5,8",
            "kg CO2e/kg",
            "gwp_A1_A3_per_kg",
            Decimal(0),
            "JK 235/75R17.5 JUH5 EPD A1-A3 GWP per kg tyre mass",
            "Derived per_tyre/32.8 rounded 6 d.p.; Sphera background",
        ),
        (
            "jk_bus",
            "D2-017",
            "235/75R17.5 JUH5",
            "PDF p.7 content table",
            "kg (assuming weight column kg)",
            "content_table_weight_sum",
            Decimal(0),
            "JK 235/75R17.5 EPD content sum (REJECTED: no column unit)",
            "Fails closure (28.969 vs 32.8 kg) and omits column unit header",
        ),
        (
            "jk_bus",
            "D2-018",
            "235/75R17.5 JUH5",
            "PDF pp.4,7",
            "kg (assuming weight column kg)",
            "content_table_difference",
            Decimal(0),
            "JK 235/75R17.5 EPD content gap (REJECTED: no column unit)",
            "Unreconciled mass gap on unitless p.7 content table",
        ),
    ]
    for src_k, rec_id, scope, loc, unit, field, tol, app, boundary in jk_heavy:
        specs.append(
            ExpectedRecordSpec(
                source_key=src_k,
                bundle_id="all-vehicle-research-delta-02",
                record_id=rec_id,
                expected_locator=loc,
                expected_unit=unit,
                expected_scope=scope,
                expected_powertrain=None,
                expected_field=field,
                applicability=app,
                scientific_boundary=boundary,
                transformation=field,
                tolerance=tol,
            )
        )

    for rec_id, loc, unit, field, app, boundary in [
        (
            "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-fu",
            "PDF pp 5 and 8",
            "kg CO2e/FU",
            "jk-ux-royale-a1-a3-per-fu",
            "JK 215/55R18 UX Royale passenger car tyre A1-A3 GWP per FU",
            "ISO 14025 EPD GWP-GHG (Sphera MLC 2024.2), proxy passenger tyre",
        ),
        (
            "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-tyre",
            "PDF pp 4,5,8",
            "kg CO2e/item",
            "jk-ux-royale-a1-a3-per-tyre",
            "JK 215/55R18 UX Royale passenger car tyre A1-A3 GWP per tyre",
            "Derived (0.6779/0.016 = 42.36875); Sphera background proxy",
        ),
        (
            "01_tyre_screening.csv:jk-ux-royale-a1-a3-per-kg",
            "PDF pp 4,5,8",
            "kg CO2e/kg",
            "jk-ux-royale-a1-a3-per-kg",
            "JK 215/55R18 UX Royale passenger car tyre A1-A3 GWP per kg",
            "Derived (42.36875/10.49 = 4.038966); Nexon requires mass scaling",
        ),
    ]:
        specs.append(
            ExpectedRecordSpec(
                source_key="jk_ux",
                bundle_id="track13-private-reference-v1",
                record_id=rec_id,
                expected_locator=loc,
                expected_unit=unit,
                expected_scope="01_tyre_screening.csv",
                expected_powertrain=None,
                expected_field=field,
                applicability=app,
                scientific_boundary=boundary,
                transformation=field,
            )
        )

    for rec_id, unit, field, app, boundary, b01 in [
        (
            "R0147",
            "kg",
            "kerb_mass_min",
            "Dzire Petrol kerb weight min (REJECTED: combines MT & AMT under MT family scope)",
            "Brochure combines MT+AMT trims in 920-960 kg range",
            False,
        ),
        (
            "R0148",
            "kg",
            "kerb_mass_max",
            "Dzire Petrol kerb weight max (REJECTED: combines MT & AMT under MT family scope)",
            "Brochure combines MT+AMT trims in 920-960 kg range",
            False,
        ),
        (
            "R0149",
            "km/L",
            "certified_fuel_economy",
            "Dzire Petrol MT ARAI certified fuel economy (Batch 01 verified)",
            "Certified brochure figure; explicitly labeled (MT)",
            True,
        ),
        (
            "R0150",
            "kg",
            "gvw",
            "Dzire Petrol GVW (Batch 01 verified across petrol trims)",
            "Shared petrol GVW specification on p.5",
            True,
        ),
    ]:
        specs.append(
            ExpectedRecordSpec(
                source_key="dzire",
                bundle_id="all-vehicle-research-v1",
                record_id=rec_id,
                expected_locator="PDF p.5 technical specs",
                expected_unit=unit,
                expected_scope="Dzire petrol MT family",
                expected_powertrain="ICE_PETROL",
                expected_field=field,
                applicability=app,
                scientific_boundary=boundary,
                transformation="direct_table_transcription",
                allow_already_verified_batch01=b01,
            )
        )

    return {(s.bundle_id, s.record_id): s for s in specs}


def evaluate_records(
    db_records: list[DbParameterRecord],
    extracted_by_source: dict[str, dict[str, ExtractedObservation]],
    hashes_by_source: dict[str, str],
    manifest: dict[tuple[str, str], ExpectedRecordSpec] | None = None,
) -> list[VerificationDecision]:
    """Cross-check DB records strictly against expected manifest and extracted PDF values."""
    expected = manifest if manifest is not None else build_expected_manifest()

    if len(db_records) != len(expected):
        raise ValueError(
            f"Expected exactly {len(expected)} DB records for the 6 Batch-02 audited sources, found {len(db_records)}"
        )

    seen_keys: set[tuple[str, str]] = set()
    decisions: list[VerificationDecision] = []

    for rec in db_records:
        key = (rec.bundle_id, rec.record_id)
        if key in seen_keys:
            raise ValueError(f"Duplicate DB record identity {key}")
        seen_keys.add(key)
        if key not in expected:
            raise ValueError(f"Unexpected DB record identity {key} (code={rec.code})")

        spec = expected[key]
        src_spec = SOURCE_SPECS[spec.source_key]
        if rec.citation_key != src_spec.citation_key:
            raise ValueError(
                f"Citation key mismatch for {key}: got {rec.citation_key}, expected {src_spec.citation_key}"
            )
        if rec.scope != spec.expected_scope:
            raise ValueError(
                f"Scope mismatch for {key}: got {rec.scope!r}, expected {spec.expected_scope!r}"
            )
        if rec.powertrain != spec.expected_powertrain:
            raise ValueError(
                f"Powertrain mismatch for {key}: got {rec.powertrain!r}, expected {spec.expected_powertrain!r}"
            )
        if rec.field != spec.expected_field:
            raise ValueError(
                f"Field mismatch for {key}: got {rec.field!r}, expected {spec.expected_field!r}"
            )
        if _normalize_unit(rec.stored_unit) != _normalize_unit(spec.expected_unit):
            raise ValueError(
                f"Stored unit mismatch for {key}: got {rec.stored_unit!r}, expected {spec.expected_unit!r}"
            )
        if rec.stored_locator != spec.expected_locator:
            raise ValueError(
                f"Stored locator mismatch for {key}: got {rec.stored_locator!r}, expected {spec.expected_locator!r}"
            )

        obs_map = extracted_by_source.get(spec.source_key) or {}
        if rec.record_id not in obs_map:
            raise ValueError(f"Missing extracted observation for {key}")
        obs = obs_map[rec.record_id]

        pinned_sha = hashes_by_source[spec.source_key]
        if pinned_sha != src_spec.expected_sha256:
            raise ValueError(f"Unpinned SHA-256 for {key}: {pinned_sha}")

        if _normalize_unit(obs.locator_verified) != _normalize_unit(rec.stored_locator):
            raise ValueError(
                f"Extracted locator {obs.locator_verified!r} != stored locator {rec.stored_locator!r} for {key}"
            )

        if obs.failure_reason:
            target = "unverified"
            reason = obs.failure_reason
        else:
            if _normalize_unit(obs.computed_unit) != _normalize_unit(rec.stored_unit):
                raise ValueError(
                    f"Extracted unit {obs.computed_unit!r} != stored unit {rec.stored_unit!r} for {key}"
                )
            if obs.computed_value is None:
                raise ValueError(f"Missing computed_value for {key}")
            delta = abs(Decimal(str(rec.stored_value)) - obs.computed_value)
            if delta > spec.tolerance:
                raise ValueError(
                    f"Numerical mismatch for {key}: stored={rec.stored_value}, extracted={obs.computed_value} (delta={delta})"
                )
            target = "verified"
            reason = f"Exact PDF value, unit, locator, derivation, and SHA-256 verified ({obs.transformation})"

        changed = rec.current_verification != target
        decisions.append(
            VerificationDecision(
                record_id=rec.record_id,
                bundle_id=rec.bundle_id,
                citation_key=rec.citation_key,
                code=rec.code,
                pinned_sha256=pinned_sha,
                locator=rec.stored_locator,
                source_value=obs.source_value,
                source_unit=obs.source_unit,
                stored_value=str(rec.stored_value),
                stored_unit=rec.stored_unit,
                transformation=obs.transformation,
                applicability=spec.applicability,
                scientific_boundary=spec.scientific_boundary,
                target_verification=target,
                changed=changed,
                reason=reason,
            )
        )

    missing = set(expected) - seen_keys
    if missing:
        raise ValueError(f"Missing expected records: {sorted(missing)}")
    return decisions


def fetch_target_records(cur: psycopg.Cursor[Any]) -> list[DbParameterRecord]:
    citation_keys = [s.citation_key for s in SOURCE_SPECS.values()]
    cur.execute(
        """
        SELECT p.id::text, p.code, s.citation_key, eo.bundle_id, eo.record_id,
               coalesce(eo.scope, ''), eo.powertrain, eo.field,
               p.base_value, p.unit_symbol, coalesce(p.locator, ''),
               p.verification, p.reviewed_by, p.reviewed_at, p.assumption_note,
               eo.id, eo.verification
        FROM mobius.parameter p
        JOIN mobius.dataset_version dv ON dv.id = p.dataset_version_id
        JOIN mobius.source s ON s.id = p.source_id
        JOIN mobius_private.reference_parameter_link rpl ON rpl.parameter_id = p.id
        JOIN mobius_private.evidence_observation eo ON eo.id = rpl.observation_id
        WHERE dv.label = %s
          AND s.citation_key = ANY(%s)
        ORDER BY s.citation_key, eo.record_id, p.code
        """,
        (VERSION_LABEL, citation_keys),
    )
    return [
        DbParameterRecord(
            parameter_id=row[0],
            code=row[1],
            citation_key=row[2],
            bundle_id=row[3],
            record_id=row[4],
            scope=row[5],
            powertrain=row[6],
            field=row[7],
            stored_value=Decimal(str(row[8])),
            stored_unit=row[9],
            stored_locator=row[10],
            current_verification=row[11],
            reviewed_by=row[12],
            reviewed_at=row[13],
            assumption_note=row[14],
            observation_id=row[15],
            observation_verification=row[16],
        )
        for row in cur.fetchall()
    ]


def apply_decisions(
    conn: psycopg.Connection[Any],
    db_records: list[DbParameterRecord],
    decisions: list[VerificationDecision],
) -> tuple[int, int]:
    """Persist guarded decisions and write immutable audit_log + correction entries."""
    by_code = {r.code: r for r in db_records}
    verified_updates = 0
    restored_unverified = 0
    restored_items: list[str] = []

    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM mobius.dataset_version WHERE label = %s", (VERSION_LABEL,)
        )
        dv_row = cur.fetchone()
        if not dv_row:
            raise RuntimeError(f"Dataset version {VERSION_LABEL!r} not found")
        dv_id = dv_row[0]

        for dec in decisions:
            rec = by_code[dec.code]
            spec = build_expected_manifest()[(dec.bundle_id, dec.record_id)]
            # Never erase Batch-01 review text on R0149/R0150 if already clean
            if (
                spec.allow_already_verified_batch01
                and rec.current_verification == "verified"
            ):
                continue

            audit_tag = (
                f"[Guarded PDF Audit 2026-12-08: status={dec.target_verification}; "
                f"record={dec.bundle_id}/{dec.record_id}; sha256={dec.pinned_sha256[:16]}; "
                f"source={dec.source_value} {dec.source_unit}; boundary={dec.scientific_boundary}]"
            )
            existing_note = rec.assumption_note or ""
            new_note = (
                existing_note
                if audit_tag in existing_note
                else f"{existing_note} | {audit_tag}".strip(" |")
            )

            needs_param_update = (
                rec.current_verification != dec.target_verification
                or audit_tag not in existing_note
                or (
                    dec.target_verification == "verified"
                    and rec.reviewed_by != REVIEWER
                )
            )
            if not needs_param_update:
                continue

            if dec.target_verification == "unverified":
                # Restore to unverified while preserving prior history in audit_log & assumption_note
                cur.execute(
                    """
                    UPDATE mobius.parameter
                    SET verification = 'unverified',
                        reviewed_by = %s,
                        reviewed_at = now(),
                        assumption_note = %s
                    WHERE id = %s
                    """,
                    (REVIEWER, new_note, rec.parameter_id),
                )
                if rec.current_verification == "verified":
                    restored_unverified += 1
                    restored_items.append(f"{dec.record_id}({dec.code})")
            else:
                cur.execute(
                    """
                    UPDATE mobius.parameter
                    SET verification = 'verified',
                        reviewed_by = %s,
                        reviewed_at = now(),
                        assumption_note = %s
                    WHERE id = %s
                    """,
                    (REVIEWER, new_note, rec.parameter_id),
                )
                verified_updates += 1

            cur.execute(
                """
                INSERT INTO mobius.audit_log (actor, table_name, operation, row_id, outcome, detail)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    REVIEWER,
                    "mobius.parameter",
                    "REVALIDATE_RESTORE"
                    if dec.target_verification == "unverified"
                    else "REVALIDATE_VERIFY",
                    rec.parameter_id,
                    dec.target_verification,
                    json.dumps(
                        {
                            "record_id": dec.record_id,
                            "bundle_id": dec.bundle_id,
                            "code": dec.code,
                            "previous_verification": rec.current_verification,
                            "previous_reviewed_by": rec.reviewed_by,
                            "previous_reviewed_at": rec.reviewed_at.isoformat()
                            if rec.reviewed_at
                            else None,
                            "previous_assumption_note": rec.assumption_note,
                            "decision": asdict(dec),
                        }
                    ),
                ),
            )

        if restored_items:
            cur.execute(
                "DELETE FROM mobius.correction WHERE code = %s", (CORRECTION_CODE,)
            )
            cur.execute(
                """
                INSERT INTO mobius.correction (
                    id, code, found_on, old_dataset_version_id, new_dataset_version_id,
                    item, problem, evidence, resolution, affected_run_ids
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    CORRECTION_CODE,
                    date(2026, 12, 8),
                    dv_id,
                    dv_id,
                    ", ".join(sorted(restored_items)),
                    (
                        "Prior Batch-02 script marked all rows under source citation keys as verified "
                        "without verifying table column units or variant applicability."
                    ),
                    (
                        "JK Truck/Bus EPDs (p.7) omit Weight column units and fail declared mass balance "
                        "(53.17 vs 58.06 kg; 28.969 vs 32.8 kg); Dzire p.5 kerb range 920-960 kg spans both MT & AMT."
                    ),
                    (
                        "Restored 6 unsupported rows to 'unverified' in mobius.parameter "
                        "(preserving original unverified rows in mobius_private.evidence_observation) "
                        "and logged original review history in mobius.audit_log."
                    ),
                    [],
                ),
            )
    return verified_updates, restored_unverified


def run_verification(
    database_url: str,
    apply: bool = False,
    confirm_db: bool = False,
    report_path: Path | None = None,
) -> dict[str, Any]:
    if apply and not confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")

    hashes_by_source: dict[str, str] = {}
    extracted_by_source: dict[str, dict[str, ExtractedObservation]] = {}
    for key, spec in SOURCE_SPECS.items():
        sha, pages = extract_pdf_pages(spec)
        hashes_by_source[key] = sha
        extracted_by_source[key] = EXTRACTORS[key](pages)

    db_url = database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            db_records = fetch_target_records(cur)
        decisions = evaluate_records(db_records, extracted_by_source, hashes_by_source)

        verified_count = sum(
            1 for d in decisions if d.target_verification == "verified"
        )
        unverified_count = sum(
            1 for d in decisions if d.target_verification == "unverified"
        )
        restored_ids = [
            d.record_id for d in decisions if d.target_verification == "unverified"
        ]

        updated = (0, 0)
        if apply:
            updated = apply_decisions(conn, db_records, decisions)
            conn.commit()
        else:
            conn.rollback()

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.verification, count(*)
                FROM mobius.parameter p
                JOIN mobius.dataset_version dv ON dv.id = p.dataset_version_id
                WHERE dv.label = %s
                GROUP BY p.verification
                ORDER BY p.verification
                """,
                (VERSION_LABEL,),
            )
            overall_counts = dict(cur.fetchall())

    summary = {
        "dataset_version": VERSION_LABEL,
        "audited_target_rows": len(decisions),
        "batch02_plus_jk_ux_plus_dzire_verified": verified_count,
        "restored_to_unverified": restored_ids,
        "restored_count": unverified_count,
        "applied": apply,
        "updated_verified": updated[0],
        "updated_restored": updated[1],
        "overall_dataset_counts": overall_counts,
        "decisions": [asdict(d) for d in decisions],
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument(
        "--apply", action="store_true", help="Persist audit updates to PostgreSQL."
    )
    parser.add_argument(
        "--confirm-db", action="store_true", help="Confirm target database write."
    )
    parser.add_argument(
        "--private-dir", type=Path, default=None, help="Override MOBIUS_PRIVATE_DIR."
    )
    parser.add_argument(
        "--report", type=Path, default=None, help="Optional JSON report path."
    )
    args = parser.parse_args()
    if args.private_dir is not None:
        os.environ["MOBIUS_PRIVATE_DIR"] = str(args.private_dir)

    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")

    summary = run_verification(
        args.database_url,
        apply=args.apply,
        confirm_db=args.confirm_db,
        report_path=args.report,
    )
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k != "decisions"},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
