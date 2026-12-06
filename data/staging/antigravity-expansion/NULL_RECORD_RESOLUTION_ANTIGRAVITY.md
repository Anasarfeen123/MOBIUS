# Null Placeholder Resolution Candidates (Antigravity Expansion)

Baseline feature branch (`9c8ce90`) has **8 null placeholders** (`tyre_sets_lifetime=3` is already populated).
All 8 candidate resolutions are staged under `placeholder_updates/<group>/<code>.yaml` with `verification: unverified` and `publication_status: draft`, leaving baseline `data/records/` untouched for Codex/curator review.

| Code | Baseline Unit | Candidate Value | Citation / Evidence | Classification & Caveat |
|---|---|---|---|---|
| `assembly-electricity-nexon-plant` | `kWh/vehicle` | `361.111111` | `tata-pv-annual-report-fy26` (p. 77) | Marked `record_type: parameter`; company average proxy (not Pune/Sanand split) |
| `assembly-thermal-nexon-plant` | `MJ/vehicle` | `740.0` | `tata-pv-annual-report-fy26` (p. 77) | Marked `record_type: parameter`; company average proxy |
| `logistics-rail-freight-factor` | `kg CO2e/tonne-km` | `0.0115` (`kg CO2/tonne-km`) | `niti-freight-2021` Exhibit 3-1 p. 31 | GOI/RMI India rail avg (CO2 basis) |
| `logistics-road-freight-factor` | `kg CO2e/tonne-km` | `0.101` (`kg CO2/tonne-km`) | `niti-freight-2021` Exhibit 3-1 p. 31 | GOI/RMI India road avg (contrast with GIZ 12-16t `0.050`) |
| `maintenance-tyres` | `kg CO2e/tyre` (updated to `kg CO2e/item`) | `30.038971` (scaled 9.5 kg SUV tyre) | `shanbag-manjare-2020` Table 1 MRF Goa | Bottom-up India MRF BOM + USLCI/CEA/GHGPI (`range: 8.5-11.0 kg`) |
| `maintenance-fluids` | `kg CO2e/vehicle` | `75.302` (ICE) / alt `22.587` (EV) | `tata-nexon-ice-manual-2026` + EV manual | Variant-split schedule over 150,000 km; EV eliminates 35L motor oil |
| `service_interval_km` | `km` | `15000` (ICE oil) / range `7500-30000` | `tata-nexon-ice-manual-2026` & EV manual | EV check-up 7,500 km; ICE engine oil 15,000 km |
| `distribution_distance_km` | `km` | `1000` (provisional range `200-2200`) | West India corridor screening | **Provisional estimate** awaiting Tata Motors factory dispatch log |
