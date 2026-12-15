# Kerb evidence follow-up — accepted checkpoint, 2026-12-14

This review is documentary only. The accepted live candidate digest remains
`4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`.
Do not alter values, source permissions, classifications or release status on the
basis of this document without a separate reviewed update and new acceptance receipt.

| Variant | Existing kg | Evidence located | Disposition |
|---|---:|---|---|
| Honda QC1 1.5 kWh | 89.5 | [Official Honda QC1](https://www.honda2wheelersindia.com/e2w/products/qc1), dimensions/kerb weight | Current OEM declaration corroborated; capture edition and evidence qualification separately. |
| BYD Seal Performance AWD | 2185 | [Official BYD India](https://bydautoindia.com/bydseal), Performance column | OEM declaration corroborated; capture edition and permissions separately. |
| BYD Atto 3 Superior 60.48 kWh | 1750 | [Manufacturer brochure via dealer](https://byd.modygroup.co.in/bydatto3-10-07-2024/new_BYD-ATTO3Brochure.pdf), page 18 | Page image and text inspected; matching Superior battery and weight. Historical brochure; not document-hash pinned. |
| Bajaj Freedom 125 Disc LED | 149 | [OEM manual](https://cdn.bajajauto.com/-/media/assets/bajajauto/customer-service/owners-manual/owners-manual-pdf/owner-manual-pdf-2026/freedom-125_jh-36-37-38.pdf), p.7 | Text confirms Disc LED weight; screenshot unavailable. Bi-fuel configuration; current petrol-only run does not model mixed fuel operation. |
| Nissan Magnite Tekna+ Turbo CVT | 1103 | [OEM October 2024 brochure](https://www-asia.nissan-cdn.net/content/dam/Nissan/in/brochures/Magnite_FL_14102024.pdf), p.46 | Text confirms merged turbo MT/CVT mass cell; screenshot unavailable. Shared column, not independent transmission-specific weighing. |
| VW Virtus Topline 1.0 TSI MT | 1208 | [Earlier OEM technical specifications](https://www.volkswagen.co.in/en/models/virtus.html/__layer/layers/specifications/virtus/virtus-chrome-technical-specifications.layer) | Historical declaration corroborated. [Newer OEM table](https://www.volkswagen.co.in/en.html/__layer/layers/specifications/virtus/master.layer) gives 1210 kg. Resolve edition/model-year before exact qualification. |
| Mahindra Treo HRT | 387 | [Raghavan, Vaid and Sen, WEVJ 2025, Table 1](https://www.mdpi.com/2032-6653/16/10/554), EV2a | Comparable study observation corroborated by indexed table; full page unavailable. Not a proven Treo identity. |
| Chetak 3501, Rizta, S1 Pro | 109.242513348249 each | Existing ITF workbook Transport!H5 | Shared estimate; source cell and complete vehicle-specific derivations still need review. |
| Roadster X | 108.942513348249 | Existing ITF workbook Transport!J5 | Source cell and complete derivation still need review. |
| Starbus EV | 13595.1906888089 | Existing ITF workbook Transport!T5 | Source cell, battery configuration and derivation still need review. |

Seven observations corroborated, five workbook-derived records remain to be
independently reconstructed. None of these observations alone confers publication
permission. The existing 88/100 strict kerb evidence qualification and 27 material
holds remain unchanged. All 100 vehicles already have supported internal calculation
scenarios, so freeze the accepted dataset for the event rather than introduce
unnecessary numerical changes.

## Remaining acceptance gates

- The two engine integration holds have successful isolated-harness and disposable
  PG17 evidence, but their explicit deployed-workflow closure criterion remains unmet.
- Five hydrogen holds distinguish modeled scenarios from actual pilot evidence.
- Eighteen fuel-economy holds and two governance holds remain open. The 27 total
  is unchanged; see REMAINING_BLOCKERS.md.
- No push-triggered workflow run was returned for the prior viewer commit
  `ee7acaa939a8390eb32358c0b295ba310f1c3b6d`; this is not a CI pass.
- The opt-in live HTTP regression test exercises 103 successful scenarios and
  fail-closed default hydrogen requests without persisting any results. Run it
  with the authorized research environment and the documented read-only options.
