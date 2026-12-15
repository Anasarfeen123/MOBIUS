# Canonical inventory applicability follow-up (15 December 2026)

Read-only audit of all 111 successful canonical results, latest result per 100 variants.
All seven stages reconcile. This is not scientific release approval.

## Confirmed reporting defect

Canonical clone process code `stage-proxy-9d1378e6d1065a659736241f014da81a-lfp-eol-recovered-materials-verma-2026` was not recognized by the exact-name recovery classifier. The five known recovered material output identifiers are tracked outputs, not unresolved treatment burdens. No substitution credit is granted. The read-only recount of pinned snapshots gives 722 raw cut-off occurrences, including 165 tracked recovered outputs across 33 vehicles, leaving 557 unresolved occurrences (16 distinct identifiers). The previous persisted metadata counted 717 unresolved occurrences and had already separated five recovered outputs; 160 additional occurrences across 32 vehicles were misclassified. Both counting bases reconcile to 557. All 72 partial inventories remain partial. Existing immutable result receipts retain their original classifications; create new runs after deploying the corrected code.

## Confirmed graph applicability problem

Two cloned Nexon petrol maintenance processes are present in the canonical graph. Ten diesel variants report petrol spark plugs and gasoline fuel filter cut-offs. The entire maintenance stage, including connected burdens, must be reviewed for each diesel variant rather than simply deleting two cut-off exchanges.

OEM source candidates:
- [Kia Carens normal maintenance schedule](https://www.kia.com/content/dam/kia2/in/en/content/carens-manual/topics/chapter8_4.html): separates petrol spark plugs from diesel filter cartridge, distinguishes normal and severe duty, includes diesel-specific service items.
- [Kia Sonet normal maintenance schedule](https://www.kia.com/content/dam/kia2/in/en/content/manuals/topics/chapter8_4_1.html): same powertrain distinction; select applicable transmission and fuel-quality conditions.
- [Mahindra Scorpio-N owner manual](https://mvault-cloudfront.mahindra.com/2025/08/26/Owners-Manuals/Scorpio-N/Scorpio-N-Owners-Manual.html).
- [Mahindra Thar owner manual](https://mvault-cloudfront.mahindra.com/Owner%27s-Manual/THAR%20OG%20HTML_12OCT2026/default1.html).
- [Mahindra XUV 3XO owner manual](https://mvault-cloudfront.mahindra.com/Owner%27s-Manual/XUV%203XO_HTML_31Aug2026/file3D0000529800.html).

Candidate URLs are not ingested or rights-qualified observations. Match exact model year, trim, fuel and duty; pin edition, locator and applicable replacement quantities; obtain compatible production LCIs before replacing the graph. A schedule by itself does not provide an emissions factor.

Affected diesel models: Bolero Pik-Up, Carens, Creta, Fortuner Legender, Hector, Intra V30, Scorpio-N, Sonet, Thar, XUV 3XO. Five CNG variants need separate petrol/CNG applicability checks. Review LFP recycling on hybrids and the Mirai; do not infer actual battery chemistry from a generic pack mass proxy.

## Remaining scientific work

- Resolve actual missing waste treatment, maintenance and PVDF providers (557 occurrences after the reporting correction), preserving explicit source-required gaps.
- Harmonize physical-gas inventories to the approved review basis; do not relabel aggregate AR4/AR5 or unknown-basis CO2e values as AR6. Acquire gas-resolved data or compatible replacements.
- Evaluate supported E0 full-chain research scenarios separately from legacy TTW. E20, diesel, CNG and hydrogen require their own qualified pathway inputs.
- Qualify fuel economy, material-provider applicability and hydrogen pathway assumptions; retain screening grades until evidence changes.
- Build corrected successor graphs on an isolated restore, preserve historical pins/results, run 103-scenario acceptance and check all stage totals, then seek explicit release review before a cloud cutover.

No live graph, approval, permission or historical result changes were made. The PR adds an explicit diesel applicability limitation, not a corrected diesel inventory. The new accounting and UI tests still need full local regression and browser verification.

## Validation update — 15 December 2026

The contributor's receipt at `0d6aa550be416a0905965d4866b597a9790b2f4f` reports 31 focused backend tests passed, 19 DB-gated skips, 271 Vitest passes, lint/typecheck/build passed; Playwright at the earlier head had 68/69 initial passes and a successful isolated rerun after restoring the generated seed file. These are not full latest-head database/browser acceptance. Live read-only verification confirms 111 historical runs, 100 variants, six unresolved material conflicts, 665 publication findings, and unchanged fingerprint `caf79c05ef5de5f9d664ea160e8d4a59819c0371ac230043a770d3d5885d971e`. The older 27-hold report does not represent the current canonical conflict registry.

The follow-up adds an independent research-classification trigger for battery recycling applicability, including cases where no maintenance mismatch is present. The warning indicates unverified applicability, not proof of an incorrect chemistry for every HEV/FCEV. New focused tests cover both graph and flat input shapes. The added tests must be executed before acceptance. No scientific inventory values or live Supabase records were changed.
