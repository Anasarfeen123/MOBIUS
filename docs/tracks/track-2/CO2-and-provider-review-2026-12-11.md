# Fossil CO2 Classification & LFP Provider Review — 11 Dec 2026

## 1. Fossil CO2 classification audit (`A11` / `A12`)

Read-only inspection of `mobius_recovery_20261208` (`nexon-research-scenario-20261208-v3`) confirms:

- **119** `co2_fossil_air` exchange groups across 119 distinct processes (`0` unverified/missing-source groups):
  - `materials`: `ghgpi-ippu-2016` (12), `bpcl-wadilube-ar-2023-24` (1)
  - `assembly`: `cea-co2-v22` (1), `ghgpi-transport-2016` (1)
  - `distribution`: `giz-teri-freight-calculator-2022` (1)
  - `maintenance`: `bpcl-wadilube-ar-2023-24` (1)
  - `use`: `ember-india-2025` (67), `cea-co2-v22-workbook` (18), `ghgpi-fuel-combustion-2016` (7), `epa-ghg-hub-2025` (5), `cea-co2-v22` (2), `ghgpi-transport-2016` (2), `cea-co2-v20` (1)
- **2** `co2_biogenic_air` groups (biogenic/non-fossil).
- Full redacted group-level export (no restricted `may_redistribute_values = false` quantities): [co2-fossil-origin-review-20261211.json](../../../data/exports/hybrid/co2-fossil-origin-review-20261211.json).

### Live openLCA `AR6-100` mapping constraint

Live IPC inspection of `FLCAC_COMMONS_MERGED` (`AR6-100`, `a6206006-65bc-395c-8dc9-f12262f45a04`) shows:
- `b6f010fb-a764-3063-af2d-bcb8309a97b7` (`Carbon dioxide`) **is** present in `AR6-100` (`1.0 kg CO2e/kg`).
- `349b29d1-3e58-4c66-98b9-9d1a076efd2e` (`Carbon dioxide, fossil`) is **not** present in `FLCAC_COMMONS_MERGED` `AR6-100` `impactFactors`.

The generic CO2 flow is characterized by the live `AR6-100`; the fossil-specific flow is not. The research mapping in `flow_mappings.toml` targets the fossil-specific flow, so it requires the pinned research `ImpactCategory` from `api/app/engine/ar6_method_equivalence.py`, which characterizes that flow at `1.0 kg CO2e/kg`. The shared openLCA runner now checks the selected category against every mapped elementary flow in the bundle and refuses calculation if any factor is missing. Therefore, running this research mapping against the unchanged live `AR6-100` fails before calculation instead of silently returning a zero fossil-CO2 impact.

## 2. PVDF and sulfuric acid providers (`A08`)

Live IPC search of `FLCAC_COMMONS_MERGED` (2,559 processes, 74,797 flows):
- **Sulfuric acid:** `Sulfuric acid; at plant` (`1b6afe73-a064-33a3-87b0-265ae10851e9`, `31-33: Manufacturing/3251: Basic Chemical Manufacturing`, 16 exchanges including `Sulfur; at plant` `48187a93-fc4e-3c80-98c2-5b0eaafc07d4` at `0.33 kg`) exists as a physical USLCI unit process. Track 3's `build_nexon_closure_v1.py` already models the India-adapted candidate `uslci-sulfuric-acid-open-2007`.
- **PVDF binder:** No physical PVDF unit process exists in `FLCAC_COMMONS_MERGED`. The only fluoropolymer process match is `Polyvinylfluoride Bridge; USLCI to USEEIO` (`080e1cca-c723-4941-b238-ef5af1e5a8a3`), which is **PVF** (not PVDF) and a monetary EEIO bridge (`56.57 USD` of `Other basic inorganic chemicals`). PVDF remains an explicit physical cutoff in `lfp_open_inventory.py`, with conditional ACS-abstract sensitivity evaluated separately via `pvdf_cell_sensitivity()` in `api/app/calc/evidence_sensitivities.py`.

### Follow-up after the team edition decision (11 Dec 2026)

Track 4 confirmed the team selection of `IPCC-AR6-GWP100-ERRATA-2025`. A04 now provides a distinct, pinned openLCA method/category package that adds the source-confirmed fossil CO2 flow at `1.0 kg CO2e/kg` and corrects the 17 factors that differ from the live source category. A12 therefore maps the A11 source-confirmed fossil CO2 groups to `Carbon dioxide, fossil` in **research scope only**. The original live `FLCAC_COMMONS_MERGED` `AR6-100` remains unchanged; the selected-category check prevents the research mapping from running against that category without the fossil-flow factor. This research candidate is not production approved and creates no equivalence attestation.
