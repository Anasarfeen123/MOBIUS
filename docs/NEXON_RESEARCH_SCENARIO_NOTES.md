# MOBIUS Track 3 — Tata Nexon Research Scenario Scientific Accounting Notes

**Document status:** Team-generated engineering modeling note (`source_type='team'`, `RESEARCH-SCENARIO-INTERNAL`).  
**Not a publisher document:** This note documents parameter choices, cut-offs, boundaries, and uncertainty for dataset `nexon-research-scenario-20261208`. It does not represent an official OEM certification or formal AR6 production publication.

## 1. Purpose & Classification
This scenario models a 150,000 km comparative lifecycle comparison between:
- **Tata Nexon 1.2L Revotron 6MT** (Petrol ICE)
- **Tata Nexon.ev 45 kWh LFP** (BEV)

Results are **mixed-GWP internal research scenario runs** (`RESEARCH-SCENARIO-MIXED-GWP100`), explicitly separated from illustrative synthetic demos (`illustrative=true`) and from strict production-ready AR6 runs (`production_ready=false`).

## 2. Itemized Scientific Accounting Review (Section 9)

| Accounting item | Current scenario value & source | Verification / boundary status | Limitations & sensitivity |
| --- | --- | --- | --- |
| **Petrol exact kerb mass** | `1229 kg` midpoint (`1180–1278 kg`, `tata-nexon-ice-manual-2026` PDF p. 295) | `model_family_range`; single-trim 6MT kerb weight unpublished in 2026 manual/brochure | ±49 kg sensitivity (`1180–1278 kg`) shifts glider materials & freight slightly |
| **Petrol certified fuel efficiency** | `17.857143 km/L` (`5.6 L/100 km`, Abdul-Manan et al. 2022 Table 1 p. 3, 2020 cohort) + real-world factor `k_rw = 1/1.20` (`0.833333`) | `estimated` (`source_observation_verified` against 2020 cohort PDF; 2026 OEM brochure/manual omits ARAI FE) | Sensitivity range `14.0–17.86 km/L` and `k_rw 0.70–0.90` strongly move use phase |
| **EV exact battery pack mass** | `283.018868 kg` (`45 kWh / 0.159 kWh/kg`, ANL GPRA2026 proxy) | `estimated` (`derivation_verified`; external GPRA2026 PDF unpinned via HTTP 403; OEM pack mass unpublished) | Remaining vehicle mass = `1585 - 283.02 - 11.45 - 12 = 1278.53 kg` glider closure |
| **Battery disposal & treatment** | `lfp-pack-eol-cutoff` (`283.02 kg`, `is_cutoff=true`, BWM Rules 2022) | Cut off cleanly per `cutoff` disclosure rules | Excludes hydrometallurgical/pyrometallurgical LFP EOL burden & any lithium/iron recovery credits |
| **Coolants, brake fluid & filters** | `petrol-filters-and-coolant-cutoff` & `ev-coolant-and-filters-cutoff` (`is_cutoff=true`) | Cut off cleanly without zero-fill masking; 8 replacement tyres (`JK UX Royale` 9.6 kg proxy) + `33.8 L` ICE / `4.5 L` EV oil included per km | Minor omitted fluid/filter burdens (~1–2% of maintenance) |
| **Assembly allocation** | `361.111 kWh` + `740 MJ` thermal (`Tata PV FY26 Integrated AR` p. 77) | Company-average indirect + direct energy per PV unit | Not plant- or model-line metered |
| **Petrol fuel-cycle boundary** | **Tank-to-Wheel (TTW) operational fuel** (`69.3 kg CO2/GJ * 44.3 MJ/kg * 0.7475 kg/L = 2.295 kg CO2/L`), WTT (`17.3 g/MJ`) only on `29.601 kg` initial fill | Narrower than EV's upstream+generation electricity factor (`CEA v22`) | Adding operational petrol WTT (`+17.3 g/MJ ≈ +5,767 kg CO2e` over 150,000 km) widens the EV advantage by ~18 percentage points; keeping TTW-only shrinks it |
| **E20 applicability** | Modeled as **E0 fossil gasoline benchmark** (`bio_frac = 0`) | Gazette S.O. 860(E) mandates E20 RON95 in 2026; India sugarcane/grain ethanol WTT + ILUC LCA unverified | E20 biogenic tailpipe offset without WTT ethanol EF would overstate ICE reduction |
| **Material provider compatibility** | Mix of Indian EPDs (`Tata CRCA`, `SG Parsol 4mm`), NITI Al, ICA global Cu, Green NCAP 4th ed. proxies (`PI/rubber/CI`), Sphera V6 aux battery, Hao 2017 China LFP (`109.3 kg CO2e/kWh`) | `RESEARCH-SCENARIO-MIXED-GWP100` mixes AR4, AR5, AR6, EN 15804+A2, and unconfirmed study GWPs | Blocks production AR6 publication (`characterisation.toml` unapproved) |

## 3. Why the Baseline 2.35% EV Advantage Is NOT a Definitive Vehicle Ranking
In the baseline central scenario (`27,935.01` vs `28,607.03 kg CO2e`, `-672.02 kg CO2e` / `-2.35%` before retirement credits):
- Switching CEA grid from FY2025-26 (`0.675 kg CO2/kWh`) across the CEA v22 historical series (`up to 0.769 kg CO2/kWh`) adds `~2,190 kg CO2e` to Nexon.ev, reversing the ranking.
- Switching petrol from TTW-only to WTW (`+17.3 g/MJ`) adds `~5,767 kg CO2e` to Nexon Petrol, strongly favoring Nexon.ev.
- Varying LFP battery intensity (`56.2–109.3 kg CO2e/kWh`), `k_rw` (`0.70–0.90`), and `fe_test` (`14.0–17.86 km/L`) spans thousands of kg CO2e.
Therefore, the baseline `-2.35%` difference falls well inside parametric and boundary uncertainty and must never be presented as an unconditional comparative assertion.
