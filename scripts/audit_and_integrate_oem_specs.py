#!/usr/bin/env python3
"""Audit all 436 OEM candidates + 26 gaps and integrate verified local-PDF specs into 2026-04-india-v0.1.

Strictly non-fabricating:
- Requires an uncorrupted, readable local PDF pinned by SHA-256 + exact page/line regex verification.
- Holds model-family midpoints, unverified estimates, PDF-absent values, corrupt PDFs, and missing PDFs.
- Never fabricates Tata Nexon 1.2L Revotron 6MT kerb mass/ARAI FE or Nexon.ev 45 kWh pack mass,
  never writes vehicle_composition/vehicle_product_system, and never promotes datasets to published.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid5

import psycopg

REPO = Path(__file__).resolve().parents[1]
PRIVATE_DIR = Path.home() / "mobius-private"
CATALOG_JSON = (
    REPO
    / "data/private/antigravity-expansion-original-20261206/vehicles/vehicles_catalog.json"
)
REVIEW_CSV = (
    REPO
    / "data/staging/antigravity-expansion/vehicles/vehicle_specification_review.csv"
)
AUDIT_NAMESPACE = UUID("8b7d4c4a-9456-48e0-a2f1-8b4d0e6a3a21")


@dataclass(frozen=True)
class PdfMeta:
    path: Path
    sha256: str
    readable: bool
    pages: list[str]
    error: str | None = None


PDF_CACHE: dict[str, PdfMeta] = {}


def load_pdf(path_str: str) -> PdfMeta:
    if path_str in PDF_CACHE:
        return PDF_CACHE[path_str]
    p = Path(path_str)
    if not p.is_file():
        meta = PdfMeta(p, "", False, [], "file_missing")
        PDF_CACHE[path_str] = meta
        return meta
    with p.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    info = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True, errors="ignore")
    if info.returncode != 0:
        err = (info.stderr or "pdfinfo_failed").strip().splitlines()[0]
        meta = PdfMeta(p, sha, False, [], f"corrupt_or_unreadable_pdf:{err}")
        PDF_CACHE[path_str] = meta
        return meta
    txt = subprocess.run(
        ["pdftotext", "-layout", str(p), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    ).stdout
    pages = txt.split("\x0c")
    meta = PdfMeta(p, sha, True, pages, None)
    PDF_CACHE[path_str] = meta
    return meta


def search_pdf(
    pdf_path: str, page: int | None, pattern: str
) -> tuple[bool, int | None, str]:
    meta = load_pdf(pdf_path)
    if not meta.readable:
        return False, None, meta.error or "unreadable"
    indices = [page] if page is not None else list(range(1, len(meta.pages) + 1))
    rx = re.compile(pattern, re.IGNORECASE | re.DOTALL)
    for pg in indices:
        if pg < 1 or pg > len(meta.pages):
            continue
        text = meta.pages[pg - 1]
        m = rx.search(text)
        if m:
            s = text.rfind("\n", 0, m.start()) + 1
            e = text.find("\n", m.start())
            if e == -1:
                e = len(text)
            snippet = re.sub(r"\s+", " ", text[s:e]).strip()[:160]
            return True, pg, snippet
    return False, None, ""


def _num_rx(val: float) -> str:
    if float(val).is_integer():
        n = int(val)
        return rf"(?<![\d.]){n}(?![\d.])|{n:,}"
    return rf"(?<![\d.]){re.escape(f'{val:g}')}(?![\d.])"


# Exact anchored rules per (variant_code, specification_code) -> (pdf_path, page_1based_or_None, regex, locator_desc, evidence_class)
# Only entries that pass explicit line-level PDF checks are eligible for DB verification.
VERIFIED_RULES: dict[tuple[str, str], tuple[str, int | None, str, str, str]] = {
    # --- Ather 450S / 450X (Batch 01 ather.pdf p.1) ---
    ("ather-450s-29kwh-2025", "kerb_weight_kg"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Kerb\s+weight\s+108\s*kg\s*/\s*111\.6\s*kg",
        "PDF p. 1, Specifications & Features, Kerb weight (450S column 1: 108 kg)",
        "manufacturer_declared",
    ),
    ("ather-450s-29kwh-2025", "battery_capacity_kwh"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Installed\s+capacity\s+2\.9\s*kWh\s*/\s*3\.7\s*kWh",
        "PDF p. 1, Range & Battery, Installed capacity (450S column 1: 2.9 kWh)",
        "manufacturer_declared",
    ),
    ("ather-450s-29kwh-2025", "idc_range_km"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Certified\s+Range\s+122\s*km\s*/\s*161\s*km",
        "PDF p. 1, Range & Battery, Certified Range (450S column 1: 122 km IDC)",
        "certified_test",
    ),
    ("ather-450x-37kwh-2025", "kerb_weight_kg"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Kerb\s+weight\s+108\s*kg\s*/\s*111\.6\s*kg\s+108\s*kg\s*/\s*111\.6\s*kg",
        "PDF p. 1, Specifications & Features, Kerb weight (450X middle column: 111.6 kg)",
        "manufacturer_declared",
    ),
    ("ather-450x-37kwh-2025", "battery_capacity_kwh"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Installed\s+capacity\s+2\.9\s*kWh\s*/\s*3\.7\s*kWh\s+2\.9\s*kWh\s*/\s*3\.7\s*kWh",
        "PDF p. 1, Range & Battery, Installed capacity (450X middle column: 3.7 kWh)",
        "manufacturer_declared",
    ),
    ("ather-450x-37kwh-2025", "idc_range_km"): (
        "/home/udarsh/mobius-private/batch01/ather.pdf",
        1,
        r"Certified\s+Range\s+122\s*km\s*/\s*161\s*km\s+126\s*km\s*/\s*161\s*km",
        "PDF p. 1, Range & Battery, Certified Range (450X middle column: 161 km IDC)",
        "certified_test",
    ),
    # --- Maruti Swift Petrol MT & CNG (Batch 01 swift.pdf p.6) ---
    ("maruti-swift-z12e-petrol-mt-2025", "engine_displacement_cc"): (
        "/home/udarsh/mobius-private/batch01/swift.pdf",
        6,
        r"Engine\s+Capacity\s*\(cc\)\s+1197",
        "PDF p. 6, Technical Specifications, Engine Capacity (cc): 1197",
        "manufacturer_declared",
    ),
    ("maruti-swift-z12e-petrol-mt-2025", "arai_fuel_efficiency_kmpl"): (
        "/home/udarsh/mobius-private/batch01/swift.pdf",
        6,
        r"Fuel\s+Efficiency.*?24\.8\s*km/l\s*\(MT\)",
        "PDF p. 6, Technical Specifications, Fuel Efficiency: 24.8 km/l (MT)",
        "certified_test",
    ),
    ("maruti-swift-z12e-cng-2025", "engine_displacement_cc"): (
        "/home/udarsh/mobius-private/batch01/swift.pdf",
        6,
        r"Engine\s+Capacity\s*\(cc\)\s+1197",
        "PDF p. 6, Technical Specifications, Engine Capacity (cc): 1197",
        "manufacturer_declared",
    ),
    ("maruti-swift-z12e-cng-2025", "arai_fuel_efficiency_km_per_kg"): (
        "/home/udarsh/mobius-private/batch01/swift.pdf",
        6,
        r"32\.85\s*km/kg\s*\(MT\)",
        "PDF p. 6, Technical Specifications, CNG Fuel Efficiency: 32.85 km/kg (MT)",
        "certified_test",
    ),
    # --- Honda Amaze 3G ZX CVT ---
    ("honda-amaze-3g-zx-cvt-2025", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Kerb\s+Weight\s*\(kg\)\s+952\s*-\s*986",
        "PDF p. 32, Technical Specifications, Kerb Weight lower bound: 952 kg",
        "model_family_range",
    ),
    ("honda-amaze-3g-zx-cvt-2025", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Kerb\s+Weight\s*\(kg\)\s+952\s*-\s*986",
        "PDF p. 32, Technical Specifications, Kerb Weight upper bound: 986 kg",
        "model_family_range",
    ),
    ("honda-amaze-3g-zx-cvt-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Power\s*\(kW\s*\[PS\]\s*@\s*rpm\)\s+66\s*\[90\]",
        "PDF p. 32, Technical Specifications, Power: 66 kW @ 6000 rpm",
        "manufacturer_declared",
    ),
    ("honda-amaze-3g-zx-cvt-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Torque\s*\(Nm\s*@\s*rpm\)\s+110\s*@\s*4\s*800",
        "PDF p. 32, Technical Specifications, Torque: 110 Nm @ 4800 rpm",
        "manufacturer_declared",
    ),
    ("honda-amaze-3g-zx-cvt-2025", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Fuel\s+Tank\s+Capacity\s*\(Litres\)\s+35",
        "PDF p. 32, Technical Specifications, Fuel Tank Capacity: 35 L",
        "manufacturer_declared",
    ),
    ("honda-amaze-3g-zx-cvt-2025", "arai_fuel_efficiency_kmpl"): (
        "/mnt/d/MOBIUS/EV/honda_amaze.pdf",
        32,
        r"Fuel\s+Efficiency.*?19\.46\s*\(CVT\)",
        "PDF p. 32, Technical Specifications, Fuel Efficiency: 19.46 km/l (CVT)",
        "certified_test",
    ),
    # --- Mahindra Thar LXT Diesel 4WD ---
    ("mahindra-thar-lxt-diesel-4wd-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/mahindra_thar.pdf",
        18,
        r"Engine\s+Capacity\s*\(cm3\).*?2184",
        "PDF p. 18, Technical Specifications, mHawk 2184 cm3",
        "manufacturer_declared",
    ),
    ("mahindra-thar-lxt-diesel-4wd-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/mahindra_thar.pdf",
        18,
        r"Max\s+Power\s*\(kW\s*@\s*r/min\).*?111\.9\s*kW\s*@\s*3750",
        "PDF p. 18, Technical Specifications, 2.2L mHawk Max Power: 111.9 kW @ 3750 rpm",
        "manufacturer_declared",
    ),
    ("mahindra-thar-lxt-diesel-4wd-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/mahindra_thar.pdf",
        18,
        r"Max\s+Torque\s*\(Nm\s*@\s*r/min\).*?330\s*Nm\s*@\s*1500-3000",
        "PDF p. 18, Technical Specifications, 2.2L mHawk Max Torque: 330 Nm",
        "manufacturer_declared",
    ),
    ("mahindra-thar-lxt-diesel-4wd-2025", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/mahindra_thar.pdf",
        18,
        r"Fuel\s+Tank\s+Capacity\s*\(litre\).*?2\.2\s*L\s*mHawk:\s*55",
        "PDF p. 18, Technical Specifications, Fuel Tank Capacity 2.2L mHawk: 55 L",
        "manufacturer_declared",
    ),
    # --- Mahindra Scorpio-N Z8L Diesel 4WD ---
    ("mahindra-scorpion-z8l-diesel-4wd-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/mahindra_scorpion.pdf",
        23,
        r"128\.6\s*kW\s*@\s*3500",
        "PDF p. 23, Technical Specifications, Diesel AT/4WD Max Power: 128.6 kW @ 3500 rpm",
        "manufacturer_declared",
    ),
    ("mahindra-scorpion-z8l-diesel-4wd-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/mahindra_scorpion.pdf",
        23,
        r"400\s*Nm\s*@\s*1750-2750",
        "PDF p. 23, Technical Specifications, Diesel Z8L 4WD Torque: 400 Nm",
        "manufacturer_declared",
    ),
    ("mahindra-scorpion-z8l-diesel-4wd-2025", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/mahindra_scorpion.pdf",
        23,
        r"Ventilated\s+Disc\s+Front\s*&\s*Rear\s+57\s*L",
        "PDF p. 23, Technical Specifications, Fuel Tank Capacity: 57 L",
        "manufacturer_declared",
    ),
    # --- Mahindra XUV 3XO ---
    ("mahindra-xuv3xo-ax5-diesel-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Max\.\s*Power.*?85\.8\s*kW\s*@\s*3750",
        "PDF p. 28, Technical Specifications, 1.5L Diesel Max Power: 85.8 kW",
        "manufacturer_declared",
    ),
    ("mahindra-xuv3xo-ax5-diesel-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Max\.\s*Torque.*?300\s*Nm\s*@\s*1500-2500",
        "PDF p. 28, Technical Specifications, 1.5L Diesel Max Torque: 300 Nm",
        "manufacturer_declared",
    ),
    ("mahindra-xuv3xo-ax5-diesel-2025", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Fuel\s+Tank\s*\(L\)\s+42",
        "PDF p. 28, Technical Specifications, Fuel Tank: 42 L",
        "manufacturer_declared",
    ),
    ("mahindra-xuv3xo-mx1-petrol-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Max\.\s*Power\s+82\s*kW\s*@\s*5000",
        "PDF p. 28, Technical Specifications, 1.2L TCMPFi Max Power: 82 kW",
        "manufacturer_declared",
    ),
    ("mahindra-xuv3xo-mx1-petrol-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Max\.\s*Torque\s+200\s*Nm\s*@\s*1500-3500",
        "PDF p. 28, Technical Specifications, 1.2L TCMPFi Max Torque: 200 Nm",
        "manufacturer_declared",
    ),
    ("mahindra-xuv3xo-mx1-petrol-2025", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/mahindra_xuv3xo.pdf",
        28,
        r"Fuel\s+Tank\s*\(L\)\s+42",
        "PDF p. 28, Technical Specifications, Fuel Tank: 42 L",
        "manufacturer_declared",
    ),
    # --- Skoda Kylaq ---
    ("skoda-kylaq-prestige-10tsi-mt-2025", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/skoda_kylaq.pdf",
        21,
        r"Kerb\s+weight\s+\[kg\]\s+1\s*169\s*-\s*1\s*219",
        "PDF p. 21, Technical Specifications, Kerb weight MT lower bound: 1169 kg",
        "model_family_range",
    ),
    ("skoda-kylaq-prestige-10tsi-mt-2025", "gvw_kg_min"): (
        "/mnt/d/MOBIUS/EV/skoda_kylaq.pdf",
        21,
        r"Gross\s+weight\s+\[kg\]\s+1\s*630",
        "PDF p. 21, Technical Specifications, Gross weight: 1630 kg",
        "manufacturer_declared",
    ),
    ("skoda-kylaq-prestige-10tsi-mt-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/skoda_kylaq.pdf",
        21,
        r"Displacement\s+\[cm3\]\s+999",
        "PDF p. 21, Technical Specifications, Displacement: 999 cm3",
        "manufacturer_declared",
    ),
    ("skoda-kylaq-prestige-10tsi-mt-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/skoda_kylaq.pdf",
        21,
        r"Max\.\s*power\s+\[kW\s+at\s+rpm\]\s+85\s*/",
        "PDF p. 21, Technical Specifications, Max power: 85 kW",
        "manufacturer_declared",
    ),
    ("skoda-kylaq-prestige-10tsi-mt-2025", "arai_fuel_efficiency_kmpl"): (
        "/mnt/d/MOBIUS/EV/skoda_kylaq.pdf",
        21,
        r"Fuel\s+consumption\s+\[Kmpl\]\s+MT\s*-\s*19\.31",
        "PDF p. 21, Technical Specifications, Fuel consumption MT: 19.31 km/l",
        "certified_test",
    ),
    # --- Toyota Urban Cruiser Hyryder & Innova Hycross ---
    ("toyota-hyryder-s-cng-2025", "kerb_weight_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"Kerb\s+Weight\s+1245\s*kg",
        "PDF p. 14, Specifications, E-CNG Kerb Weight: 1245 kg",
        "manufacturer_declared",
    ),
    ("toyota-hyryder-s-cng-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"Displacement\s+1462\s*cm3",
        "PDF p. 14, Specifications, E-CNG Displacement: 1462 cm3",
        "manufacturer_declared",
    ),
    ("toyota-hyryder-s-cng-2025", "arai_fuel_efficiency_km_per_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"Fuel\s+Efficiency\s+26\.6\s*km/kg\s*\[CNG\s*mode\]",
        "PDF p. 14, Specifications, CNG Fuel Efficiency: 26.6 km/kg",
        "certified_test",
    ),
    ("toyota-hyryder-s-neodrive-2025", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"2WD\s+5MT:\s*1155kg\s*~\s*1185kg",
        "PDF p. 14, Specifications, NeoDrive 2WD 5MT lower bound: 1155 kg",
        "model_family_range",
    ),
    ("toyota-hyryder-s-neodrive-2025", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"2WD\s+6AT:\s*1190kg\s*~\s*1210kg",
        "PDF p. 14, Specifications, NeoDrive 2WD max bound across 5MT/6AT table: 1210 kg",
        "model_family_range",
    ),
    ("toyota-hyryder-s-neodrive-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"Displacement\s+1462\s*cm3",
        "PDF p. 14, Specifications, NeoDrive Displacement: 1462 cm3",
        "manufacturer_declared",
    ),
    ("toyota-hyryder-s-neodrive-2025", "arai_fuel_efficiency_kmpl"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"2WD\s+5MT:\s*21\.12\s*km/l",
        "PDF p. 14, Specifications, NeoDrive 2WD 5MT Fuel Efficiency: 21.12 km/l",
        "certified_test",
    ),
    ("toyota-hyryder-v-strong-hybrid-2025", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"1265\s*kg\s*~\s*1295\s*kg",
        "PDF p. 14, Specifications, Strong Hybrid Kerb Weight lower bound: 1265 kg",
        "model_family_range",
    ),
    ("toyota-hyryder-v-strong-hybrid-2025", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"1265\s*kg\s*~\s*1295\s*kg",
        "PDF p. 14, Specifications, Strong Hybrid Kerb Weight upper bound: 1295 kg",
        "model_family_range",
    ),
    ("toyota-hyryder-v-strong-hybrid-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"1490\s*cm3",
        "PDF p. 14, Specifications, Strong Hybrid Displacement: 1490 cm3",
        "manufacturer_declared",
    ),
    ("toyota-hyryder-v-strong-hybrid-2025", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"Battery\s+Voltage\s*\(Nominal\).*?177\.6\s*V",
        "PDF p. 14, Specifications, Nominal Battery Voltage: 177.6 V",
        "manufacturer_declared",
    ),
    ("toyota-hyryder-v-strong-hybrid-2025", "arai_fuel_efficiency_kmpl"): (
        "/mnt/d/MOBIUS/EV/toyota_hyryder.pdf",
        14,
        r"27\.97\s*km/l",
        "PDF p. 14, Specifications, Strong Hybrid Fuel Efficiency: 27.97 km/l",
        "certified_test",
    ),
    ("toyota-innova-hycross-zx-hybrid-2025", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/toyota_innova_hycross.pdf",
        1,
        r"Displacement\s+1987\s*cm3",
        "PDF p. 1, Specifications, Displacement: 1987 cm3",
        "manufacturer_declared",
    ),
    ("toyota-innova-hycross-zx-hybrid-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/toyota_innova_hycross.pdf",
        1,
        r"Max\s+Output.*?147\s*kW\s*\(197\.13\s*HP\)",
        "PDF p. 1, Specifications, Hybrid Combined Max Output: 147 kW",
        "manufacturer_declared",
    ),
    # --- Tata Tigor.ev ---
    ("tata-tigor-ev-26-2025", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/tigor-ev-brochure.pdf",
        24,
        r"Battery\s+Pack\s+26\s*kWh",
        "PDF p. 24, Technical Specifications, Battery Pack: 26 kWh",
        "manufacturer_declared",
    ),
    ("tata-tigor-ev-26-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/tigor-ev-brochure.pdf",
        24,
        r"Electric\s+Motor\s+Power\s*\(kW/PS\)\s+55\s*kW",
        "PDF p. 24, Technical Specifications, Electric Motor Power: 55 kW",
        "manufacturer_declared",
    ),
    ("tata-tigor-ev-26-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/tigor-ev-brochure.pdf",
        24,
        r"Electric\s+Motor\s+Torque\s*\(Nm\)\s+170\s*Nm",
        "PDF p. 24, Technical Specifications, Electric Motor Torque: 170 Nm",
        "manufacturer_declared",
    ),
    ("tata-tigor-ev-26-2025", "arai_range_km"): (
        "/mnt/d/MOBIUS/EV/tigor-ev-brochure.pdf",
        25,
        r"ARAI\s+Certified\s+Full\s+Charge\s+Range\s*\(km\)\s+315",
        "PDF p. 25, Technical Specifications, ARAI Range: 315 km",
        "certified_test",
    ),
    ("tata-tigor-ev-26-2025", "boot_space_l"): (
        "/mnt/d/MOBIUS/EV/tigor-ev-brochure.pdf",
        24,
        r"Boot\s+Space\s*\(litre\)\s+316",
        "PDF p. 24, Technical Specifications, Boot Space: 316 L",
        "manufacturer_declared",
    ),
    # --- Tata Tiago.ev LR 24 ---
    ("tata-tiago-ev-lr-24-2025", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        214,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+1104-1176\s*kg",
        "PDF p. 214, Owner Manual Specifications, Kerb weight lower bound: 1104 kg",
        "model_family_range",
    ),
    ("tata-tiago-ev-lr-24-2025", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        214,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+1104-1176\s*kg",
        "PDF p. 214, Owner Manual Specifications, Kerb weight upper bound: 1176 kg",
        "model_family_range",
    ),
    ("tata-tiago-ev-lr-24-2025", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/tiago-brouchure-evf-final.pdf",
        30,
        r"24\s*kWh\s+battery\s+pack",
        "PDF p. 30, Brochure Specifications, LR Battery Pack: 24 kWh",
        "manufacturer_declared",
    ),
    ("tata-tiago-ev-lr-24-2025", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        212,
        r"Nominal\s+voltage\s+320\s*V",
        "PDF p. 212, Owner Manual Specifications, Nominal voltage: 320 V",
        "manufacturer_declared",
    ),
    ("tata-tiago-ev-lr-24-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/tiago-brouchure-evf-final.pdf",
        33,
        r"Electric\s+Motor\s+Power\s*\(kW\)\s+45\s+55",
        "PDF p. 33, Brochure Specifications, LR Motor Power: 55 kW",
        "manufacturer_declared",
    ),
    ("tata-tiago-ev-lr-24-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/tiago-brouchure-evf-final.pdf",
        33,
        r"Electric\s+Motor\s+Torque\s*\(Nm\)\s+110\s+114",
        "PDF p. 33, Brochure Specifications, LR Motor Torque: 114 Nm",
        "manufacturer_declared",
    ),
    ("tata-tiago-ev-lr-24-2025", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        106,
        r"\(24kWh\):\s*285\s*Km\s*\(P1\s*\+\s*P2\)",
        "PDF p. 106, Owner Manual, MIDC (P1+P2) 24 kWh Range: 285 km",
        "certified_test",
    ),
    ("tata-tiago-ev-lr-24-2025", "coolant_capacity_l"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        211,
        r"BCS\s+4\.3\s*±\s*0\.1\s*L.*?TCS\s+Coolant\s+qty\.:\s*3\s*L",
        "PDF p. 211, Fluids & Capacities, BCS 4.3 L + TCS 3 L = 7.3 L",
        "calculated",
    ),
    ("tata-tiago-ev-lr-24-2025", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/tiago-ev-mce-2.pdf",
        211,
        r"Refrigerant\s+R-134a.*?490\s*±\s*20\s*gm",
        "PDF p. 211, Fluids & Capacities, Refrigerant R-134a: 490 g",
        "manufacturer_declared",
    ),
    # --- Tata Punch.ev LR 40 & MR 30 ---
    ("tata-punch-ev-lr-40-2026", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        270,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+1260-1365",
        "PDF p. 270, Owner Manual Weight Table, Kerb upper bound: 1365 kg",
        "model_family_range",
    ),
    ("tata-punch-ev-lr-40-2026", "gvw_kg_max"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        270,
        r"Gross\s+vehicle\s+weight\s*\(Laden\),\s*kg\s+1670-1775",
        "PDF p. 270, Owner Manual Weight Table, GVW upper bound: 1775 kg",
        "model_family_range",
    ),
    ("tata-punch-ev-lr-40-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/punch-ev-brochure-june.pdf",
        4,
        r"40kWh\s+LFP\s+prismatic\s+cell",
        "PDF p. 4, Brochure Highlights, Battery Pack: 40 kWh LFP",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-lr-40-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/punch-ev-brochure-june.pdf",
        24,
        r"Electric\s+Motor\s+Power\s*\(kW\)\s+65\s+95",
        "PDF p. 24, Technical Specifications, 40 kWh Motor Power: 95 kW",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-lr-40-2026", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        141,
        r"For\s+40\s*kWh\s*-\s*UP\s+TO\s+468\s*km\*\s*\(P1\+P2\)",
        "PDF p. 141, Owner Manual, MIDC P1+P2 40 kWh Range: 468 km",
        "certified_test",
    ),
    ("tata-punch-ev-lr-40-2026", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        267,
        r"0\.67\s*\+\s*0\.03\s*L",
        "PDF p. 267, Fluids & Capacities, Transaxle Oil: 0.67 L",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-lr-40-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        267,
        r"Refrigerant\s+R-134a.*?540±20\s*gms",
        "PDF p. 267, Fluids & Capacities, Refrigerant R-134a: 540 g",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-lr-40-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        274,
        r"at\s+the\s+same\s+intervals\s+of\s+7500\s*kms",
        "PDF p. 274, Service Schedule, Maintenance Interval: 7500 km",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        270,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+1260-1365",
        "PDF p. 270, Owner Manual Weight Table, Kerb lower bound: 1260 kg",
        "model_family_range",
    ),
    ("tata-punch-ev-mr-30-2026", "gvw_kg_min"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        270,
        r"Gross\s+vehicle\s+weight\s*\(Laden\),\s*kg\s+1670-1775",
        "PDF p. 270, Owner Manual Weight Table, GVW lower bound: 1670 kg",
        "model_family_range",
    ),
    ("tata-punch-ev-mr-30-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/punch-ev-brochure-june.pdf",
        24,
        r"Electric\s+Drivetrain\s+Punch\.ev\s+30\s+Punch\.ev\s+40",
        "PDF p. 24, Technical Specifications, Punch.ev 30 kWh",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        268,
        r"Option\s+II\s*\(30\s*kWh\)\s*:302\.68\s*V",
        "PDF p. 268, Owner Manual Specs, Option II 30 kWh Voltage: 302.68 V",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        268,
        r"Maximum\s+power,\s*kW\s+Option\s+I\s*:\s*95\s*kW,\s*Option\s+II\s*:\s*65\s*kW",
        "PDF p. 268, Owner Manual Specs, Option II 30 kWh Motor Power: 65 kW",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        267,
        r"0\.67\s*\+\s*0\.03\s*L",
        "PDF p. 267, Fluids & Capacities, Transaxle Oil: 0.67 L",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        267,
        r"Refrigerant\s+R-134a.*?540±20\s*gms",
        "PDF p. 267, Fluids & Capacities, Refrigerant R-134a: 540 g",
        "manufacturer_declared",
    ),
    ("tata-punch-ev-mr-30-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/punch-ev-mce-546858409904-rev00-14-10-26-web.pdf",
        274,
        r"at\s+the\s+same\s+intervals\s+of\s+7500\s*kms",
        "PDF p. 274, Service Schedule, Maintenance Interval: 7500 km",
        "manufacturer_declared",
    ),
    # --- Tata Curvv.ev 45 & 55 ---
    ("tata-curvv-ev-45-2025", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Nominal\s+voltage\s+Option\s+I\s*-\s*326\.4\s*V",
        "PDF p. 324, Owner Manual Specs, Option I Nominal voltage: 326.4 V",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-45-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Maximum\s+power,\s*kW\s+Option\s+I\s*\(a\)\s*110\s*kW",
        "PDF p. 324, Owner Manual Specs, Option I (a) Maximum power: 110 kW",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-45-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Maximum\s+torque,\s*Nm\s+215\s*Nm",
        "PDF p. 324, Owner Manual Specs, Maximum torque: 215 Nm",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-45-2025", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-x-web-brochure.pdf",
        33,
        r"502#\s*Kms",
        "PDF p. 33, Brochure Specs, Curvv.ev 45 MIDC Range: 502 km",
        "certified_test",
    ),
    ("tata-curvv-ev-45-2025", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        323,
        r"Gearbox\s+Oil.*?0\.9\s*±\s*0\.1\s*L",
        "PDF p. 323, Fluids & Capacities, Gearbox Oil: 0.9 L",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-45-2025", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        323,
        r"Refrigerant\s+R-134a.*?560±20\s*gms",
        "PDF p. 323, Fluids & Capacities, Refrigerant R-134a: 560 g",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-45-2025", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        330,
        r"Service\s+Intervals\s+In\s+Km.*?1500\s+7500\s+15000",
        "PDF p. 330, Service Schedule, Regular Interval: 7500 km",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-x-web-brochure.pdf",
        33,
        r"55\s*kWh\s+Battery\s+Pack",
        "PDF p. 33, Brochure Specs, Battery Pack: 55 kWh",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Option\s+II\s*-345\.6\s*V",
        "PDF p. 324, Owner Manual Specs, Option II Nominal voltage: 345.6 V",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Option\s+II\s*\(a\)\s*123kW",
        "PDF p. 324, Owner Manual Specs, Option II Maximum power: 123 kW",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        324,
        r"Maximum\s+torque,\s*Nm\s+215\s*Nm",
        "PDF p. 324, Owner Manual Specs, Maximum torque: 215 Nm",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        323,
        r"Gearbox\s+Oil.*?0\.9\s*±\s*0\.1\s*L",
        "PDF p. 323, Fluids & Capacities, Gearbox Oil: 0.9 L",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        323,
        r"Refrigerant\s+R-134a.*?560±20\s*gms",
        "PDF p. 323, Fluids & Capacities, Refrigerant R-134a: 560 g",
        "manufacturer_declared",
    ),
    ("tata-curvv-ev-55-2025", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/curvv-ev-owners-manual.pdf",
        330,
        r"Service\s+Intervals\s+In\s+Km.*?1500\s+7500\s+15000",
        "PDF p. 330, Service Schedule, Regular Interval: 7500 km",
        "manufacturer_declared",
    ),
    # --- Tata Harrier.ev 65 RWD & 75 AWD ---
    ("tata-harrier-ev-65-rwd-2026", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        373,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+RWD:\s*2113-2182\s*kg",
        "PDF p. 373, Owner Manual Weight Table, RWD 65 lower bound: 2113 kg",
        "model_family_range",
    ),
    ("tata-harrier-ev-65-rwd-2026", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        373,
        r"RWD:\s*2169\s*-\s*2237\s*kg",
        "PDF p. 373, Owner Manual Weight Table, RWD upper bound: 2237 kg",
        "model_family_range",
    ),
    ("tata-harrier-ev-65-rwd-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-brochure-oct-26.pdf",
        41,
        r"Battery\s+Pack\s*\(kWh\)\s+65",
        "PDF p. 41, Brochure Specs, Battery Pack: 65 kWh",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-65-rwd-2026", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        371,
        r"Nominal\s+voltage\s+384\s*V\s+377\.6\s*V",
        "PDF p. 371, Owner Manual Specs, Option I Nominal voltage: 384 V",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-65-rwd-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        371,
        r"Rear\s+Motor\s+175\s*kW",
        "PDF p. 371, Owner Manual Specs, RWD Rear Motor: 175 kW",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-65-rwd-2026", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        151,
        r"538\s*Km\s*\(P1\+P2\)",
        "PDF p. 151, Owner Manual, 65 kWh RWD MIDC P1+P2 Range: 538 km",
        "certified_test",
    ),
    ("tata-harrier-ev-65-rwd-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        370,
        r"Refrigerant\s+R-134a.*?660\s*gm\s*\+/-20",
        "PDF p. 370, Fluids & Capacities, Refrigerant R-134a: 660 g",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-65-rwd-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        377,
        r"Service\s+Intervals\s+In\s+Km.*?1500\s+7500\s+15000",
        "PDF p. 377, Service Schedule, Regular Interval: 7500 km",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-75-awd-2026", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        373,
        r"AWD:\s*2317-\s*2335\s*kg",
        "PDF p. 373, Owner Manual Weight Table, AWD 75 lower bound: 2317 kg",
        "model_family_range",
    ),
    ("tata-harrier-ev-75-awd-2026", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        373,
        r"AWD:\s*2317-\s*2335\s*kg",
        "PDF p. 373, Owner Manual Weight Table, AWD 75 upper bound: 2335 kg",
        "model_family_range",
    ),
    ("tata-harrier-ev-75-awd-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-brochure-oct-26.pdf",
        37,
        r"Empowered\s+75\s+and\s+Empowered\s+QWD\s+75",
        "PDF p. 37, Brochure Specs, 75 kWh Pack",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-75-awd-2026", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        371,
        r"Nominal\s+voltage\s+384\s*V\s+377\.6\s*V",
        "PDF p. 371, Owner Manual Specs, Option II Nominal voltage: 377.6 V",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-75-awd-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        371,
        r"AWD:\s*Front\s+Motor\s+116\s*kW.*?AWD\s*&\s*RWD\s*:\s*Rear\s+Motor\s+175\s*kW",
        "PDF p. 371, Owner Manual Specs, AWD Front 116 kW + Rear 175 kW = 291 kW",
        "calculated",
    ),
    ("tata-harrier-ev-75-awd-2026", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        151,
        r"622\s*Km\s*\(P1\+P2\)",
        "PDF p. 151, Owner Manual, QWD 75 MIDC P1+P2 Range: 622 km",
        "certified_test",
    ),
    ("tata-harrier-ev-75-awd-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        370,
        r"Refrigerant\s+R-134a.*?660\s*gm\s*\+/-20",
        "PDF p. 370, Fluids & Capacities, Refrigerant R-134a: 660 g",
        "manufacturer_declared",
    ),
    ("tata-harrier-ev-75-awd-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/harrier-ev-onwers-manual.pdf",
        377,
        r"Service\s+Intervals\s+In\s+Km.*?1500\s+7500\s+15000",
        "PDF p. 377, Service Schedule, Regular Interval: 7500 km",
        "manufacturer_declared",
    ),
    # --- Tata Sierra.ev 63 RWD ---
    ("tata-sierra-ev-63-rwd-2026", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        370,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+RWD:\s*1900\s*-\s*1967\s*kg",
        "PDF p. 370, Owner Manual Weight Table, RWD lower bound: 1900 kg",
        "model_family_range",
    ),
    ("tata-sierra-ev-63-rwd-2026", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        370,
        r"Kerb\s+weight\s*\(unladen\),\s*kg\s+RWD:\s*1900\s*-\s*1967\s*kg",
        "PDF p. 370, Owner Manual Weight Table, RWD upper bound: 1967 kg",
        "model_family_range",
    ),
    ("tata-sierra-ev-63-rwd-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/sierra-ev-brochure.pdf",
        41,
        r"63\s*kWh\s+8\.9\s*hrs",
        "PDF p. 41, Brochure Specs, Battery Pack: 63 kWh",
        "manufacturer_declared",
    ),
    ("tata-sierra-ev-63-rwd-2026", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        368,
        r"Nominal\s+voltage\s+403\.2\s*V",
        "PDF p. 368, Owner Manual Specs, Nominal voltage: 403.2 V",
        "manufacturer_declared",
    ),
    ("tata-sierra-ev-63-rwd-2026", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        150,
        r"RWD\s*-\s*566\s*Km\*\s*\(P1\+P2\)",
        "PDF p. 150, Owner Manual, RWD 63 MIDC P1+P2 Range: 566 km",
        "certified_test",
    ),
    ("tata-sierra-ev-63-rwd-2026", "brake_fluid_capacity_l"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        367,
        r"Brake\s+Fluid.*?0\.850\s*L\s*\(850\s*ml\)",
        "PDF p. 367, Fluids & Capacities, Brake Fluid: 0.85 L",
        "manufacturer_declared",
    ),
    ("tata-sierra-ev-63-rwd-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        367,
        r"Refrigerant\s+R-134a.*?670\s*\+/-\s*20\s*gm",
        "PDF p. 367, Fluids & Capacities, Refrigerant R-134a: 670 g",
        "manufacturer_declared",
    ),
    ("tata-sierra-ev-63-rwd-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        373,
        r"3rd\s+free\s+service\s*-\s*At\s+10,000\s*kms",
        "PDF p. 373, Service Schedule, Maintenance Interval: 10000 km",
        "manufacturer_declared",
    ),
    ("tata-sierra-ev-63-rwd-2026", "service_interval_months"): (
        "/mnt/d/MOBIUS/EV/sierra-ev.pdf",
        373,
        r"10,000\s*kms\.\s*OR\s*12\s*months",
        "PDF p. 373, Service Schedule, Maintenance Interval: 12 months",
        "manufacturer_declared",
    ),
    # --- Tata Nexon.ev 45 & Tata Nexon Petrol 1.2L 6MT (non-blocker verified specs only!) ---
    ("tata-nexon-ev-45-2026", "kerb_weight_kg"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        290,
        r"Option\s+I\s*-\s*1585",
        "PDF p. 290, Owner Manual Weight Table, Option I (45 kWh): 1585 kg",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "gvw_kg"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        290,
        r"Option\s+I\s*-\s*1995",
        "PDF p. 290, Owner Manual Weight Table, Option I (45 kWh) GVW: 1995 kg",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "battery_capacity_kwh"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"Battery\s+pack\s*\(kWh\)\s+45\s+30",
        "PDF p. 38, Brochure Technical Specifications, Battery pack (kWh): 45",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "pack_voltage_v"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        288,
        r"Option\s+I\s*-\s*307\.2\s*V",
        "PDF p. 288, Owner Manual Specs, Option I Nominal voltage: 307.2 V",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"Electric\s+motor\s+power\s*\(kW\)\s+106\s+95",
        "PDF p. 38, Brochure Specs, 45 kWh Electric motor power: 106 kW",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"Electric\s+motor\s+torque\s*\(Nm\)\s+215",
        "PDF p. 38, Brochure Specs, Electric motor torque: 215 Nm",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "midc_range_km"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"489#\s+275#",
        "PDF p. 38, Brochure Specs, 45 kWh Certified MIDC P1+P2 Range: 489 km",
        "certified_test",
    ),
    ("tata-nexon-ev-45-2026", "real_world_c75_range_km_low"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"C75\s+real-world\s+range\s*\(km\)\s+350-375",
        "PDF p. 38, Brochure Specs, C75 real-world range lower bound: 350 km",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "real_world_c75_range_km_high"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-brochure.pdf",
        38,
        r"C75\s+real-world\s+range\s*\(km\)\s+350-375",
        "PDF p. 38, Brochure Specs, C75 real-world range upper bound: 375 km",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        287,
        r"Gearbox\s+Oil.*?0\.9\s*±\s*0\.1\s*L",
        "PDF p. 287, Fluids & Capacities, Gearbox Oil: 0.9 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "brake_fluid_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        287,
        r"Genuine\s+Brake\s+Oil\s+DOT\s+4S\s+0\.69\s*L",
        "PDF p. 287, Fluids & Capacities, Brake Fluid: 0.69 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        287,
        r"560\s*±\s*20\s*gms",
        "PDF p. 287, Fluids & Capacities, Refrigerant R-134a: 560 g",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        305,
        r"Service\s+Intervals\s+To\s+Be\s+Km\s+1,500\s+7,500\s+15,000",
        "PDF p. 305, Service Schedule, Regular Interval: 7500 km",
        "manufacturer_declared",
    ),
    ("tata-nexon-ev-45-2026", "service_interval_months"): (
        "/mnt/d/MOBIUS/EV/nexon-ev-owner-manual-official.pdf",
        305,
        r"\b6\s+12\s+18\b",
        "PDF p. 305, Service Schedule, Month row: 6 months",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "kerb_weight_min_kg"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        296,
        r"Kerb\s+weight\s*\(unladen\)\s+1258\s+to\s+1342\s+1180\s+to\s+1278",
        "PDF p. 296, Owner Manual Weight Table, Petrol lower bound: 1180 kg",
        "model_family_range",
    ),
    ("tata-nexon-petrol-12mt-2026", "kerb_weight_max_kg"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        296,
        r"Kerb\s+weight\s*\(unladen\)\s+1258\s+to\s+1342\s+1180\s+to\s+1278",
        "PDF p. 296, Owner Manual Weight Table, Petrol upper bound: 1278 kg",
        "model_family_range",
    ),
    ("tata-nexon-petrol-12mt-2026", "gvw_kg_min"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        296,
        r"Gross\s+vehicle\s+weight\s*\(Laden\)\s+1668\s+to\s+1752\s+1590\s+to\s+1688",
        "PDF p. 296, Owner Manual Weight Table, Petrol GVW lower bound: 1590 kg",
        "model_family_range",
    ),
    ("tata-nexon-petrol-12mt-2026", "gvw_kg_max"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        296,
        r"Gross\s+vehicle\s+weight\s*\(Laden\)\s+1668\s+to\s+1752\s+1590\s+to\s+1688",
        "PDF p. 296, Owner Manual Weight Table, Petrol GVW upper bound: 1688 kg",
        "model_family_range",
    ),
    ("tata-nexon-petrol-12mt-2026", "engine_displacement_cc"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        294,
        r"Capacity\s+1497\s*cc\s+1199\s*cc",
        "PDF p. 294, Owner Manual Engine Specs, Petrol capacity: 1199 cc",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "max_power_kw"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        294,
        r"Max\.\s+Engine\s+output\s+84\.5\s*kW\s*@\s*4000\s*RPM\s+88\.2\s*KW\s*@\s*5500\s*RPM",
        "PDF p. 294, Owner Manual Engine Specs, Petrol Max power: 88.2 kW @ 5500 RPM",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "max_torque_nm"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        294,
        r"Max\.\s+Torque\s+260\s*Nm.*?170\s*Nm\s*@\s*1750-4000\s*rpm",
        "PDF p. 294, Owner Manual Engine Specs, Petrol Max torque: 170 Nm",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "fuel_tank_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-ice-brochure-may-2026.pdf",
        40,
        r"Fuel\s+Tank\s+Capacity\s*\(L\)\s+44",
        "PDF p. 40, Brochure Specs, Fuel Tank Capacity: 44 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "engine_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        292,
        r"3\.5\s*Litres\s*\(Petrol\)",
        "PDF p. 292, Fluids & Capacities, Engine Oil Petrol: 3.5 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "coolant_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        292,
        r"5\.5\s*Litres\s*\(Petrol\)",
        "PDF p. 292, Fluids & Capacities, Coolant Petrol: 5.5 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "transaxle_oil_capacity_l"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        292,
        r"Transaxle\s+Oil\s+2\.3\s*Litres",
        "PDF p. 292, Fluids & Capacities, Transaxle Oil: 2.3 L",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "refrigerant_charge_g"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        293,
        r"Refrigerant\s+R-134a.*?500±20\s*gms",
        "PDF p. 293, Fluids & Capacities, Refrigerant R-134a: 500 g",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "service_interval_km"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        317,
        r"Service\s+Intervals\s+In\s+Km\s+Km\s+1500\s+7500\s+15000",
        "PDF p. 317, Service Schedule, Maintenance Interval: 15000 km",
        "manufacturer_declared",
    ),
    ("tata-nexon-petrol-12mt-2026", "service_interval_months"): (
        "/mnt/d/MOBIUS/EV/nexon-owners-manual-2026.pdf",
        317,
        r"\b2\s+6\s+12\s+18\b",
        "PDF p. 317, Service Schedule, Maintenance Interval: 12 months",
        "manufacturer_declared",
    ),
}

CORRUPT_LOCAL_VARIANTS = {"maruti-ertiga-cng-2025"}
OTHER_MODEL_IN_PDF = {
    "ather-rizta-z-37kwh-2025": "Local ather.pdf covers 450S / 450X / Apex only; Rizta Z brochure missing.",
    "mahindra-treo-hrt-ev-2025": "Local mahindra_treo_xtra.pdf covers Treo XTRA, not Treo HRT 7.37 kWh.",
}
CITATION_WITH_PDFS = {
    "ather-energy-specs",
    "maruti-suzuki-india-specs",
    "tata-nexon-ice-manual-2026",
    "tata-nexon-ev-manual-2026",
    "tata-punch-ev-manual",
    "tata-curvv-ev-manual",
    "tata-harrier-ev-manual",
    "tata-tiago-ev-manual",
    "tata-tigor-ev-brochure",
    "tata-sierra-ev-manual",
    "honda-amaze-3g-brochure",
    "toyota-hyryder-brochure",
    "toyota-innova-hycross-brochure",
    "skoda-kylaq-brochure",
    "skoda-kushaq-brochure",
    "skoda-slavia-brochure",
    "mahindra-thar-brochure",
    "mahindra-scorpion-brochure",
    "mahindra-xuv3xo-brochure",
    "mahindra-auto-ev-specs",
}
LOCAL_PDF_VARIANT_GROUPS = {
    "maruti-suzuki-india-specs": {
        "maruti-swift-z12e-petrol-mt-2025": "/home/udarsh/mobius-private/batch01/swift.pdf",
        "maruti-swift-z12e-cng-2025": "/home/udarsh/mobius-private/batch01/swift.pdf",
        "maruti-ertiga-cng-2025": "/home/udarsh/mobius-private/batch02_pdfs/ertiga_pdf.pdf",
    },
    "mahindra-auto-ev-specs": {
        "mahindra-treo-hrt-ev-2025": "/mnt/d/MOBIUS/EV/mahindra_treo_xtra.pdf",
    },
}

UNIT_CANON = {
    "cm3": "cm3",
    "km/L": "km/L",
    "km/kg": "km/kg",
    "kg": "kg",
    "kWh": "kWh",
    "km": "km",
    "kW": "kW",
    "Nm": "Nm",
    "L": "L",
    "V": "V",
    "g": "g",
    "month": "month",
}


def resolve_source_for_pdf(pdf_path: str, orig_citation: str) -> str:
    """Map exact verified PDF to its true DB source citation_key (reusing existing keys where present)."""
    name = Path(pdf_path).name
    mapping = {
        "nexon-owners-manual-2026.pdf": "tata-nexon-ice-manual-2026",
        "nexon-ice-brochure-may-2026.pdf": "tata-nexon-ice-brochure-2026",
        "nexon-ev-owner-manual-official.pdf": "tata-nexon-ev-manual-2026",
        "nexon-ev-brochure.pdf": "tata-nexon-ev-brochure-2026",
        "punch-ev-mce-546858409904-rev00-14-10-26-web.pdf": "tata-punch-ev-manual",
        "punch-ev-brochure-june.pdf": "tata-punch-ev-brochure",
        "curvv-ev-owners-manual.pdf": "tata-curvv-ev-manual",
        "curvv-ev-x-web-brochure.pdf": "tata-curvv-ev-brochure",
        "harrier-ev-onwers-manual.pdf": "tata-harrier-ev-manual",
        "harrier-ev-brochure-oct-26.pdf": "tata-harrier-ev-brochure",
        "tiago-ev-mce-2.pdf": "tata-tiago-ev-manual",
        "tiago-brouchure-evf-final.pdf": "tata-tiago-ev-brochure",
        "tigor-ev-brochure.pdf": "tata-tigor-ev-brochure",
        "sierra-ev.pdf": "tata-sierra-ev-manual",
        "sierra-ev-brochure.pdf": "tata-sierra-ev-brochure",
        "honda_amaze.pdf": "honda-amaze-3g-brochure",
        "toyota_hyryder.pdf": "toyota-hyryder-brochure",
        "toyota_innova_hycross.pdf": "toyota-innova-hycross-brochure",
        "skoda_kylaq.pdf": "skoda-kylaq-brochure",
        "mahindra_thar.pdf": "mahindra-thar-brochure",
        "mahindra_scorpion.pdf": "mahindra-scorpion-brochure",
        "mahindra_xuv3xo.pdf": "mahindra-xuv3xo-brochure",
        "ather.pdf": "ather-energy-specs",
        "swift.pdf": "maruti-suzuki-india-specs",
    }
    return mapping.get(name, orig_citation)


def evaluate_all(conn: psycopg.Connection[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    cat = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
    by_v = {v["variant_code"]: v for v in cat["variants"]}
    with REVIEW_CSV.open(encoding="utf-8-sig") as f:
        rev_rows = list(csv.DictReader(f))

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.citation_key, s.id, l.code, l.may_store_values, l.may_transform_values, l.may_redistribute_values
            FROM mobius.source s
            JOIN mobius.licence l ON l.id = s.licence_id
            """
        )
        sources_db = {r[0]: r[1:] for r in cur.fetchall()}

        cur.execute(
            """
            SELECT vs.variant_id, vs.code, vs.quality->>'verification'
            FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            WHERE d.label = '2026-04-india-v0.1'
            """
        )
        existing_catalog_specs = {(str(r[0]), r[1]): r[2] for r in cur.fetchall()}

        cur.execute(
            """
            SELECT l.bundle_id, l.record_id, sa.source_key, p.verification
            FROM mobius_private.reference_parameter_link l
            JOIN mobius_private.evidence_observation o ON o.id = l.observation_id
            JOIN mobius_private.evidence_source_alias sa
              ON sa.bundle_id = l.bundle_id AND sa.source_id = o.source_id
            JOIN mobius.parameter p ON p.id = l.parameter_id
            WHERE sa.source_key = 'icap'
            ORDER BY l.record_id
            """
        )
        icap_rows = cur.fetchall()

    dispositions_436: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    eligible_inserts: list[dict[str, Any]] = []

    for r in rev_rows:
        vc = r["variant_code"]
        sc = r["specification_code"]
        cite = r["source_citation"]
        vobj = by_v[vc]
        spec = next(s for s in vobj["specifications"] if s["code"] == sc)
        val = float(spec["value"])
        unit = UNIT_CANON.get(spec["unit"], spec["unit"])
        basis = spec["quality"]["estimation_basis"]
        vuuid = vobj["variant_uuid"]

        src_key = cite
        pdf_path = ""
        pdf_sha = ""
        pdf_readable = False
        pg_hit: int | None = None
        locator_verified = ""
        snippet = ""
        ev_class = "unverified_candidate"

        if (vc, sc) in VERIFIED_RULES:
            pdf_path, target_pg, pat, loc_desc, ev_class = VERIFIED_RULES[(vc, sc)]
            src_key = resolve_source_for_pdf(pdf_path, cite)
            meta = load_pdf(pdf_path)
            pdf_sha = meta.sha256
            pdf_readable = meta.readable
            ok, pg_hit, snippet = search_pdf(pdf_path, target_pg, pat)
            if not ok:
                raise RuntimeError(f"Verified rule failed live PDF check for {(vc, sc)} in {pdf_path}")
            locator_verified = loc_desc
            already = existing_catalog_specs.get((vuuid, sc))
            if already is not None:
                disp = "verified_already_in_catalog_2026_04"
                note = "Verified against pinned local PDF; scalar already present in 2026-04-india-v0.1."
            else:
                disp = "verified_eligible_for_catalog_integration"
                note = "Verified verbatim against pinned local PDF; permitted for draft catalog integration."
                eligible_inserts.append(
                    {
                        "variant_id": vuuid,
                        "variant_code": vc,
                        "code": sc,
                        "value": val,
                        "unit_symbol": unit,
                        "source_citation": src_key,
                        "pdf_path": pdf_path,
                        "pdf_sha256": pdf_sha,
                        "locator": locator_verified,
                        "evidence_class": ev_class,
                        "estimation_basis": "calculated"
                        if ev_class == "calculated"
                        else "measured",
                    }
                )
        elif vc in CORRUPT_LOCAL_VARIANTS:
            pdf_path = LOCAL_PDF_VARIANT_GROUPS[cite][vc]
            meta = load_pdf(pdf_path)
            pdf_sha = meta.sha256
            pdf_readable = False
            disp = "blocked_corrupt_truncated_pdf"
            note = meta.error or "Local PDF is truncated/unreadable."
        elif vc in OTHER_MODEL_IN_PDF:
            pdf_path = (
                "/home/udarsh/mobius-private/batch01/ather.pdf"
                if vc.startswith("ather")
                else "/mnt/d/MOBIUS/EV/mahindra_treo_xtra.pdf"
            )
            meta = load_pdf(pdf_path)
            pdf_sha = meta.sha256
            pdf_readable = meta.readable
            disp = "blocked_local_pdf_covers_different_variant"
            note = OTHER_MODEL_IN_PDF[vc]
        elif basis == "estimated" or (
            sc == "kerb_weight_kg"
            and any(s["code"] == "kerb_weight_min_kg" for s in vobj["specifications"])
            and not any(
                (vc, k) == (vc, "kerb_weight_kg") and (vc, k) in VERIFIED_RULES
                for k in ("kerb_weight_kg",)
            )
            and cite in CITATION_WITH_PDFS
            and (
                cite not in LOCAL_PDF_VARIANT_GROUPS or vc in LOCAL_PDF_VARIANT_GROUPS[cite]
            )
        ):
            disp = "held_model_family_range_midpoint"
            note = "Claimed kerb_weight_kg is an unprinted model-family range/midpoint; never promote as exact variant spec."
        elif cite not in CITATION_WITH_PDFS or (
            cite in LOCAL_PDF_VARIANT_GROUPS and vc not in LOCAL_PDF_VARIANT_GROUPS[cite]
        ):
            disp = "blocked_no_local_source_file"
            note = "No local OEM specification PDF for this variant/citation on disk."
        else:
            # Has readable PDF on disk, but value/unit/context was not verified in readable PDF text
            if vc.startswith("maruti-swift"):
                disp = "held_value_mismatch_with_local_pdf"
                note = f"Brochure swift.pdf p.6 prints kerb weight as max (MT/AMT), not CSV claimed value {val}."
            elif vc == "tata-nexon-petrol-12mt-2026" and sc == "arai_fuel_efficiency_kmpl":
                disp = "held_nexon_oem_gap_absent_in_pdf"
                note = "ARAI fuel efficiency 17.44 km/L is absent from local Nexon owner manual and May 2026 brochure; blocker retained."
            else:
                disp = "held_value_absent_or_unconfirmed_in_local_pdf"
                note = "Local PDF exists, but claimed scalar/unit/variant link was not confirmed unambiguously in selectable text."

        smeta = sources_db.get(src_key)
        status_counts[disp] += 1
        dispositions_436.append(
            {
                "variant_code": vc,
                "variant_uuid": vuuid,
                "model": vobj["model"],
                "variant": vobj["variant"],
                "specification_code": sc,
                "source_citation": src_key,
                "original_review_citation": cite,
                "claimed_value": val,
                "claimed_unit": unit,
                "claimed_estimation_basis": basis,
                "local_pdf_path": pdf_path or "NONE",
                "local_pdf_sha256": pdf_sha or "NONE",
                "pdf_readable": str(pdf_readable).lower(),
                "pdf_page": str(pg_hit or ""),
                "verified_locator": locator_verified,
                "pdf_line_snippet": snippet,
                "licence_code": smeta[1] if smeta else "UNREGISTERED_CANDIDATE",
                "may_store_values": str(bool(smeta[2])).lower() if smeta else "false",
                "may_transform_values": str(bool(smeta[3])).lower() if smeta else "false",
                "may_redistribute_values": str(bool(smeta[4])).lower() if smeta else "false",
                "disposition_status": disp,
                "disposition_note": note,
            }
        )

    # Audit all 26 evidence_gap rows in mobius_private.evidence_gap
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT bundle_id, code, payload
            FROM mobius_private.evidence_gap
            ORDER BY bundle_id, code
            """
        )
        raw_gaps = cur.fetchall()

    icap_meta = load_pdf("/home/udarsh/mobius-private/batch02_pdfs/icap.pdf")
    gaps_26: list[dict[str, Any]] = []
    for bundle_id, code, payload in raw_gaps:
        decision = payload.get("decision", "")
        required = payload.get("required", "")
        cands = payload.get("source_candidates", "")
        if code == "refrigerant":
            disp_status = "remains_blocked_corrupt_icap_pdf_and_missing_disposal"
            action_note = (
                f"Local icap.pdf ({icap_meta.sha256[:12]}...) failed pdfinfo ({icap_meta.error}); "
                "all 6 ICAP parameters stay unverified in research-reference-253 and refrigerant production/disposal LCI remains absent."
            )
        elif code == "nexon-mass-bom":
            disp_status = "remains_blocked_requires_exact_oem_bom_and_kerb"
            action_note = "Exact Tata Nexon 1.2L Revotron 6MT trim kerb mass and OEM material BOM remain absent across official manuals/brochures; blocker preserved."
        elif code == "lfp-pack":
            disp_status = "remains_blocked_requires_exact_45kwh_pack_mass_and_lci"
            action_note = "45 kWh LFP chemistry and 307.2 V confirmed in OEM manual, but exact pack mass and BOM LCI remain absent; BatPaC-derived 283.02 kg stays scenario-only."
        elif code == "end-of-life":
            disp_status = "remains_blocked_no_india_elv_treatment_lci"
            action_note = "Sharma & Pandey (2020) and NITI circulars supply recovery shares / national tyre tonnage, not verified CO2e treatment LCI."
        elif code == "maintenance-tyres":
            disp_status = "remains_blocked_no_exact_nexon_fitment_tyre_epd"
            action_note = "Batch 02 JK truck/bus/UX Royale EPD checks verified 17 tyre rows under strict unit scope, but passenger Nexon fitment (215/60R16 / 195/60R16) remains unverified."
        elif code == "grid-history":
            disp_status = "remains_blocked_cea_v22_historical_workbook_not_in_repo"
            action_note = "CEA V22 FY2025-26 operational grid factor pinned; older historical Appendix C values remain research-only without official CEA V22 workbook retrieval."
        else:
            disp_status = "remains_blocked_no_verified_oem_or_route_evidence"
            action_note = f"{decision} (required: {required}; candidates: {cands})."
        gaps_26.append(
            {
                "bundle_id": bundle_id,
                "gap_code": code,
                "decision": decision,
                "required_evidence": required,
                "source_candidates": cands,
                "disposition_status": disp_status,
                "disposition_note": action_note,
            }
        )

    summary = {
        "total_oem_candidates": len(dispositions_436),
        "oem_status_counts": dict(sorted(status_counts.items())),
        "eligible_catalog_inserts_count": len(eligible_inserts),
        "total_evidence_gaps": len(gaps_26),
        "gaps_status_counts": dict(sorted(Counter(g["disposition_status"] for g in gaps_26).items())),
        "corrupt_batch02_pdfs": {
            "icap.pdf": {"sha256": icap_meta.sha256, "error": icap_meta.error, "affected_253_records": len(icap_rows)},
            "ertiga_pdf.pdf": {
                "sha256": load_pdf("/home/udarsh/mobius-private/batch02_pdfs/ertiga_pdf.pdf").sha256,
                "error": load_pdf("/home/udarsh/mobius-private/batch02_pdfs/ertiga_pdf.pdf").error,
            },
        },
        "nexon_blockers_preserved": True,
    }
    return dispositions_436, gaps_26, {**summary, "eligible_inserts": eligible_inserts}


def apply_integration(conn: psycopg.Connection[Any], inserts: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, int]:
    inserted_docs = 0
    inserted_specs = 0
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('mobius-oem-catalog-audit-2026'))")
        # Ensure each PDF is registered in source_document under its real SHA-256 without colliding on unique sha256
        cur.execute("SELECT sha256, id, source_id FROM mobius.source_document")
        existing_docs = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

        cur.execute(
            """
            SELECT s.citation_key, s.id, l.may_store_values, l.may_transform_values, l.may_redistribute_values
            FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id
            """
        )
        src_map = {r[0]: r[1:] for r in cur.fetchall()}

        # Pre-check each unique PDF needed by eligible_inserts
        for item in inserts:
            cite = item["source_citation"]
            if cite not in src_map:
                raise RuntimeError(f"Source {cite} missing from mobius.source")
            src_id, store_ok, trans_ok, redist_ok = src_map[cite]
            if not (store_ok and trans_ok):
                raise RuntimeError(f"Source {cite} licence prohibits internal storage/transform")
            sha = item["pdf_sha256"]
            if sha not in existing_docs:
                doc_id = uuid5(AUDIT_NAMESPACE, f"source-document:{sha}")
                cur.execute(
                    """
                    INSERT INTO mobius.source_document (id, source_id, sha256, storage_path, media_type)
                    VALUES (%s, %s, %s, %s, 'application/pdf')
                    """,
                    (doc_id, src_id, sha, item["pdf_path"]),
                )
                existing_docs[sha] = (doc_id, src_id)
                inserted_docs += 1

            pub_status = "verified_internal" if not redist_ok else "draft"
            # quality matches schema checks across 2026-04-india-v0.1
            qual = json.dumps(
                {
                    "source_type": "manufacturer",
                    "verification": "verified",
                    "origin": "india",
                    "transformation": "none",
                    "estimation_basis": item["estimation_basis"],
                    "publication_status": "draft",
                }
            )
            spec_id = uuid5(AUDIT_NAMESPACE, f"spec:{item['variant_id']}:{item['code']}")
            cur.execute(
                """
                INSERT INTO mobius.vehicle_specification
                  (id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note, quality, evidence_class)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s)
                ON CONFLICT (variant_id, code) DO NOTHING
                """,
                (
                    spec_id,
                    UUID(item["variant_id"]),
                    item["code"],
                    item["value"],
                    item["unit_symbol"],
                    src_id,
                    item["locator"],
                    f"Verified from pinned local PDF SHA-256 {sha[:12]} ({Path(item['pdf_path']).name}); internal scope={pub_status}.",
                    qual,
                    item["evidence_class"],
                ),
            )
            inserted_specs += cur.rowcount

        # Record audit_log & correction
        cur.execute(
            "SELECT id FROM mobius.dataset_version WHERE label = '2026-04-india-v0.1'"
        )
        cat_vid = cur.fetchone()[0]
        cur.execute(
            "SELECT id FROM mobius.correction WHERE code = 'AUDIT-2026-OEM-CATALOG-01'"
        )
        existing_corr = cur.fetchone()
        corr_problem = (
            "2026-04-india-v0.1 held only 12 specifications while 436 OEM candidate specs "
            "and 26 evidence gaps remained undispositioned."
        )
        corr_evidence = (
            f"Audited 436 OEM candidates against local PDFs and 26 gaps: integrated {inserted_specs} "
            f"verified scalar specifications and {inserted_docs} real PDF source_documents; "
            "held midpoints, mismatches, Nexon blockers, corrupt ertiga/icap PDFs, and 204 missing-PDF candidates."
        )
        corr_res = (
            "Integrated locally PDF-verified non-blocker scalar specs into 2026-04-india-v0.1 "
            "without clearing Nexon blockers or publishing draft datasets."
        )
        if existing_corr is None:
            cur.execute(
                """
                INSERT INTO mobius.correction
                  (id, code, found_on, old_dataset_version_id, new_dataset_version_id,
                   item, problem, evidence, resolution, affected_run_ids)
                VALUES (%s, 'AUDIT-2026-OEM-CATALOG-01', current_date, %s, %s,
                        'vehicle_specification, source_document (2026-04-india-v0.1)',
                        %s, %s, %s, '{}')
                """,
                (
                    uuid5(AUDIT_NAMESPACE, "correction:AUDIT-2026-OEM-CATALOG-01"),
                    cat_vid,
                    cat_vid,
                    corr_problem,
                    corr_evidence,
                    corr_res,
                ),
            )
        else:
            cur.execute(
                """
                UPDATE mobius.correction
                SET evidence = %s, resolution = %s
                WHERE code = 'AUDIT-2026-OEM-CATALOG-01'
                """,
                (corr_evidence, corr_res),
            )
        cur.execute(
            """
            INSERT INTO mobius.audit_log (actor, table_name, operation, row_id, outcome, detail)
            VALUES ('track3-audit', 'mobius.vehicle_specification', 'OEM_436_DISPOSITION',
                    %s, 'applied', CAST(%s AS jsonb))
            """,
            (
                str(cat_vid),
                json.dumps(
                    {
                        "correction_code": "AUDIT-2026-OEM-CATALOG-01",
                        "inserted_specs": inserted_specs,
                        "inserted_source_documents": inserted_docs,
                        "oem_status_counts": summary["oem_status_counts"],
                    }
                ),
            ),
        )
    return {"inserted_specs": inserted_specs, "inserted_docs": inserted_docs}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm-db", action="store_true")
    ap.add_argument("--private-out-dir", type=Path, default=PRIVATE_DIR)
    args = ap.parse_args()

    url = os.environ.get("MOBIUS_DATABASE_URL", "postgresql://mobius:mobius@127.0.0.1:55441/mobius")
    if args.apply:
        if not args.confirm_db:
            ap.error("--apply requires --confirm-db")
        if urlsplit(url).path != "/mobius":
            ap.error("Expected target database /mobius")

    with psycopg.connect(url) as conn:
        if args.apply:
            disps, gaps, full = evaluate_all(conn)
            counts = apply_integration(conn, full["eligible_inserts"], full)
            conn.commit()
            # Re-evaluate after commit so report reflects post-integration DB state
            disps, gaps, full = evaluate_all(conn)
            full["applied_counts"] = counts
        else:
            disps, gaps, full = evaluate_all(conn)
            conn.rollback()

    out_dir = args.private_out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_436 = out_dir / "oem_436_disposition_PRIVATE.csv"
    with csv_436.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(disps[0].keys()))
        w.writeheader()
        w.writerows(disps)

    csv_26 = out_dir / "gaps_26_disposition_PRIVATE.csv"
    with csv_26.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(gaps[0].keys()))
        w.writeheader()
        w.writerows(gaps)

    full_out = {
        k: v
        for k, v in full.items()
        if k != "eligible_inserts"
    }
    full_out["dispositions_436_file"] = str(csv_436)
    full_out["gaps_26_file"] = str(csv_26)
    full_out["dispositions_436"] = disps
    full_out["gaps_26"] = gaps
    json_path = out_dir / "OEM_436_AND_GAPS_26_DISPOSITION.json"
    json_path.write_text(json.dumps(full_out, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                k: full_out[k]
                for k in (
                    "total_oem_candidates",
                    "oem_status_counts",
                    "eligible_catalog_inserts_count",
                    "total_evidence_gaps",
                    "gaps_status_counts",
                    "corrupt_batch02_pdfs",
                    "nexon_blockers_preserved",
                )
                if k in full_out
            },
            indent=2,
        )
    )
    if args.apply:
        print("Applied:", full_out.get("applied_counts"))
    print(f"Wrote {csv_436}, {csv_26}, {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
