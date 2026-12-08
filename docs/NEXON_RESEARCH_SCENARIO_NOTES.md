# MOBIUS Track 3 — Tata Nexon Research Scenario Scientific Accounting Notes

**Document status:** Team-generated engineering modeling note (`source_type='team'`, `RESEARCH-SCENARIO-INTERNAL`).  
**Not a publisher document:** This note documents parameter choices, cut-offs, boundaries, and uncertainty across three distinct database states:
1. **Historical preserved research baseline (`nexon-research-scenario-20261208`):** Immutable pre-`0018` snapshot preserved for historical reproducibility (`14` `calc_run` rows, `13` succeeded results).
2. **Current internal research scenario (`nexon-research-scenario-20261208-v2`):** Rebuilt post-`0018`/`0019` snapshot (`15` `calc_run` rows, `11` succeeded results; `57` verified / `3` unverified specs) with explicit `model_family_range`, `historical_literature_proxy`, and `engineering_estimate` / `unpinned_external_reference` separation plus PR #55 GWP reconciliation.
3. **Strict production readiness (`nexon-pair-candidate-20261208`):** `production_ready = false` (`characterisation.toml` kept `"proposed"`; retains mandatory OEM `kerb_weight_kg`, `arai_fuel_efficiency_kmpl`, `battery_pack_mass_kg`, composition, and product-system blockers; enforced strict by migrations `0018` and `0019`).

It does not represent an official OEM certification or formal AR6 production publication.

## 1. Purpose & Classification
This scenario models a 150,000 km comparative lifecycle comparison between:
- **Tata Nexon Petrol** — **Provisional trim: `Nexon Pure+` 1.2L Turbo Revotron 6MT** (`sub_type` explicitly provisional; May 2026 ICE brochure PDF pp. 38–40 confirms `6MT`, `195/60 R16` road tyres, and `R16 Steel Wheels`; single-trim Pure+ 6MT kerb mass & ARAI FE unpublished).
- **Tata Nexon.ev 45 kWh LFP** (`1585 kg` OEM kerb weight confirmed on EV Owner's Manual PDF p. 298 / printed p. 290; `215/60 R16 95H` road tyres, entry `Creative 45` starts with `R16 Alloy Wheels`, EV Brochure PDF p. 38; traction battery assembly mass unpublished).

Results are **mixed-GWP internal research scenario runs** (`RESEARCH-SCENARIO-MIXED-GWP100`), explicitly opted into by internal configuration (`allow_internal_educational_use=True` + `allow_research_characterisation=True`) and strictly separated from illustrative synthetic demos (`illustrative=true`) and from strict production-ready AR6 runs (`production_ready=false`).

## 2. Itemized Scientific Accounting Review (Section 9)

| Accounting item | Current scenario value & source | Verification / boundary status | Limitations & sensitivity |
| --- | --- | --- | --- |
| **Petrol kerb mass** | `1229 kg` midpoint (`1180–1278 kg`, `tata-nexon-ice-manual-2026` **PDF p. 296 / printed p. 287**) | `verification='unverified'`, `model_family_range`, `source_observation_verified`, `derivation_verified`, `is_exact_oem_spec=false` | ±49 kg sensitivity (`1180–1278 kg`) shifts ICE total across `28,414.8–28,799.2 kg CO2e` |
| **Petrol certified fuel efficiency** | `17.857143 km/L` (`5.6 L/100 km`, Abdul-Manan et al. 2022 Table 1 p. 3, 2020 cohort) + real-world factor `k_rw = 1/1.20` (`0.833333`) | `verification='unverified'`, `historical_literature_proxy` (`source_observation_verified` against 2020 cohort PDF; 2026 OEM brochure/manual omits ARAI FE; `17.44 km/L` is secondary lead only) | Sensitivity `14.0–17.86 km/L` moves ICE total across `34,980.1–28,607.0 kg CO2e`; `k_rw 0.70–0.90` moves ICE across `33,013.1–26,893.6 kg CO2e` |
| **EV traction battery pack mass** | `283.018868 kg` (`45 kWh / 0.159 kWh/kg`, ANL GPRA2026 proxy) | `verification='unverified'`, `engineering_estimate` / `unpinned_external_reference`, `derivation_verified`, `is_exact_oem_spec=false` (OEM pack mass unpublished) | Remaining vehicle mass = `1585 - 283.02 - 11.45 - 12 = 1278.53 kg` glider closure (`130–170 Wh/kg` bounds tracked) |
| **Battery disposal & treatment** | `lfp-pack-eol-cutoff` (`283.02 kg`, `is_cutoff=true`, BWM Rules 2022) | Cut off cleanly per `cutoff` disclosure rules | Excludes hydrometallurgical/pyrometallurgical LFP EOL burden & any lithium/iron recovery credits |
| **Coolants, fluids, filters & tyres** | `petrol-filters-and-coolant-cutoff` & `ev-coolant-and-filters-cutoff` (`is_cutoff=true`); **8 replacement tyres** (2 replacements @ 50k & 100k km, `JK UX Royale` 9.6 kg proxy -> `38.774 kg CO2e/tyre`) + `33.8 L` ICE / `4.5 L` EV oil | MOBIUS excludes initial fitment (`t=0`, already in manufacturing `rubber` with spare wheel) and exact retirement (`150,000 km`). Contrasted with TERI (2026) §5.3.2 (PDF p. 59 / printed p. 46) literal `150k/50k = 3` replacements (`12` tyres) | +4 tyres (`+155.10 kg CO2e`) on both vehicles preserves `EV - ICE` diff; `195/60 R16` (~8.7 kg) tyre sensitivity reduces ICE maintenance by ~`29.1 kg CO2e` |
| **Assembly allocation** | `361.111 kWh` + `740 MJ` thermal (`Tata PV FY26 Integrated AR` p. 77) | Company-average indirect + direct energy per PV unit | Not plant- or model-line metered |
| **Petrol vs EV fuel-cycle boundary** | **Base case (`full_chain=false`)**: Petrol **TTW operational** (`2.295 kg CO2/L`; WTT `17.3 g/MJ` on initial `29.601 kg` tank fill only); EV **CEA v22 FY2025-26 generation CO2** (`0.675 kg CO2/kWh`) + T&D (`17.63%`) + charging (`87%`) | CEA v22 is **generation CO2 only** (excludes grid non-CO2 & coal upstream WTT), so base case compares operational combustion/generation CO2 on both sides (`methodology.md` §2.2) | Comparable screening WTW sensitivity adds `~5,776 kg CO2e` (`Abdul-Manan` 0.573 kg/L) / `~6,451 kg CO2e` (`ICCT` 0.640 kg/L) to petrol vs `~2,177 kg CO2e` screening non-CO2 + coal upstream to EV (pending Track 1/2 India grid WTT approval) |
| **E20 applicability** | Modeled as **E0 fossil gasoline benchmark** (`bio_frac = 0`); manual PDF p. 290 (printed p. 281) confirms Nexon is E20 compatible | Gazette S.O. 860(E) mandates E20 RON95 in 2026; India sugarcane/grain ethanol WTT + ILUC LCA unverified | Provisional TERI 2026 E20 WTW sensitivity (`0.781` WTT + `1.708` TTW kg CO2e/L -> `30,564.4 kg CO2e` ICE total) narrows WTW gap vs screening EV WTW (`-451.9 kg CO2e`), pending verified ethanol ILUC |
| **Material provider compatibility** | Mix of PR #55 Indian EPDs (`Tata CRCA`, `SG Parsol 4mm`, `EF 3.1 AR6`), NITI Al, ICA global Cu (`EF 3.0 AR5`), Green NCAP 4th ed. proxies (`PI/rubber/CI`), Sphera V6 aux battery, Hao 2017 China LFP (`109.3 kg CO2e/kWh`) | `RESEARCH-SCENARIO-MIXED-GWP100` mixes AR4, AR5, AR6, EN 15804+A2, and unconfirmed study GWPs | Blocks production AR6 publication (`characterisation.toml` stays `"proposed"`) |

## 3. Why the Baseline 2.35% EV Advantage Is NOT a Definitive Vehicle Ranking
In the baseline central scenario (`27,935.01` vs `28,607.03 kg CO2e`, `-672.02 kg CO2e` / `-2.35%` before retirement credits):
- Each `0.10 kg CO2/kWh` shift in CEA grid emission factor moves the EV lifecycle total by **`2,598.41 kg CO2e`** (e.g., `0.575 -> 25,336.60 kg`; historical `0.769 -> +2,442.50 kg`, reversing the ranking).
- Switching both sides to screening WTW (`Abdul-Manan` petrol WTT vs non-CO2 + coal upstream grid screening) increases the EV advantage to `-4,270.39 kg CO2e` at E0, whereas provisional TERI E20 WTW narrows it to `-451.91 kg CO2e`.
- Varying LFP battery manufacturing (`60–140 kg CO2e/kWh`: `25,716.5–29,316.5 kg`), `eta_chg` (`0.80–0.92`: `29,469.7–26,981.8 kg`), lifetime (`100k–250k km`), `k_rw` (`0.70–0.90`), and `fe_test` (`14.0–17.86 km/L`) spans thousands of kg CO2e.
Therefore, the baseline `-2.35%` difference falls well inside parametric and boundary uncertainty and must never be presented as an unconditional comparative assertion.

## 4. Portable Scripts & Private Archives
Scripts avoid machine-specific paths via environment variables (`MOBIUS_PRIVATE_DIR`, default `~/mobius-private`; `MOBIUS_EXTERNAL_SOURCES_DIR`; `MOBIUS_BACKUP_DIR`) so teammates can reproduce DB builds, audits, and backups across environments.
