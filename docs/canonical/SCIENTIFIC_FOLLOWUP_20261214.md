# Scientific follow-up — pack derivation and fuel evidence

2026-12-14. Read-only audit after 18/18 consolidated acceptance. Frozen release fingerprint `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`. No database or approval changes.

## Pack mass: exact consolidation defect

[Read-only SQL](battery_pack_lineage_preflight.sql) executed on live Supabase and returned 39 unique specification identities. [Review matrix](BATTERY_PACK_LINEAGE_REVIEW.csv) records old and proposed canonical link identities without exporting restricted source values. 37 formula rows refer to historical capacity specifications and density parameters; no original capacity ID belongs to the target canonical variant and no original density ID belongs to the canonical dataset. Substituting the existing canonical IDs in the read-only predicate reproduces all 37 numerical estimates, with valid units, source identity, verified density, capacity store/transform rights and mass below kerb mass. This is a counterfactual predicate check, not a live qualification update. The remaining two rows (Ace EV pinned recovery and Activa e: OEM-derived swappable battery mass) use different methods.

31/39 have an explicit matching `battery_pack` composition component. Eight lack that exact component label (Curvv.ev 45/55, Nexon.ev, Punch.ev 30/40, Windsor/Windsor Pro, XUV400); inspect detailed material composition before interpreting this as a missing pack. No graph edits.

Source checks: [Dai et al. 2019, DOI 10.3390/batteries5020048](https://www.mdpi.com/2313-0105/5/2/48), reference pack specific energy 143 Wh/kg (NMC111); [Hao et al. 2017, DOI 10.3390/su9040504](https://www.mdpi.com/2071-1050/9/4/504), Table 1, LFP 122 Wh/kg. These are historical study designs, not measured target vehicle weights. Do not assert exact OEM mass from either.

Chemistry applicability review before any remap/qualification:
- [Mahindra BE 6e/XEV 9e launch](https://www.mahindra.com/news-room/press-release/en/Mahindra-launches-BE-6e-and-XEV-9e) explicitly identifies 79 kWh LFP; current BE 6 and XEV 9e estimates use NMC111 density. [BYD SEAL](https://www.byd.com/in/car/seal.html) identifies LFP Blade chemistry; SEAL uses NMC111 density proxy. [MG Windsor](https://www.mgmotor.co.in/vehicles/windsor-ev-electric-car-in-india.html) describes LFP technology and both battery options; both Windsor rows use NMC111 density proxy. These five proxies are not confirmed chemistry-specific pack estimates. Merely replacing 143 by 122 would raise the estimate by 17.21%, outside the requested strict less-than-10% comparable-data threshold; neither source demonstrates actual vehicle pack mass. Seek contemporary pack-level measurement or documented architecture-specific design.
- [Honda Activa e FAQ](https://www.honda2wheelersindia.com/faqs/activa-e) states 10.2 kg per swappable unit and 1.314 kWh per unit; total weight arithmetic 20.4 kg is supported, but capacity basis differs from catalogued 3 kWh. Determine gross/usable rating and historical edition; do not replace either by inference.
- Ace EV: existing pinned composition agrees with the recorded pack mass; capacity source transformation is not permitted. Preserve the original recovery lineage; do not relabel the method as an ordinary formula.

## Fuel economy source corroboration

All 18 vehicle fuel holds were inspected, and the following source evidence is prioritized. These are manufacturer declarations, not independently obtained certification reports; publication permission and model-year/variant applicability remain review gates.

| Target | Independent source | Disposition |
|---|---|---|
| XUV 3XO petrol MT | [Mahindra launch, 29 April 2024](https://www.mahindra.com/news-room/press-release/en/mahindra-launches-the-xuv-3xo-the-new-disruptor-in-compact-suvs), Drive of Your Life | TCMPFi MT ARAI declaration matches the existing observation; validate 2025 model-year applicability. |
| XUV 3XO diesel MT | Same OEM table | CRDe MT ARAI declaration matches the existing observation; same applicability review. |
| Virtus Topline 1.0 MT | [VW legacy technical specifications](https://www.volkswagen.co.in/en/models/virtus.html/__layer/layers/specifications/virtus/master.layer) and [current Chrome specifications](https://www.volkswagen.co.in/en/models/virtus.html/__layer/layers/specifications/virtus/virtus-chrome-technical-specifications.layer) | The legacy OEM table agrees with the dealer record. The later Chrome edition reports a different value. Edition/trim distinction remains; preserve both observations. |
| Ertiga ZXi CNG | [Maruti Ertiga OEM page](https://www.marutisuzuki.com/arena/ertiga), [2022 launch](https://www.marutisuzuki.com/corporate/media/press-releases/2022/april/inspire-togetherness-again-maruti-suzuki-next-gen-ertiga-arrives-at-arena-showrooms) | 26.11 km/kg independently corroborated; verify ZXi (O) and review source-specific rights, not blanket licence override. |
| Splendor+ XTEC | [Hero model page](https://www.heromotocorp.com/en-in/motorcycles/splendor-plus.html?tab=splendor-plus) | Distinguishes 69 km/L XTEC from 73 km/L XTEC 2.0. Do not combine variants; independent rights review remains. |
| Freedom 125 | [Bajaj model page](https://legacy.bajajauto.com/bikes/bajaj-freedom/bajaj-freedom-125-ng04) | OEM corroborates petrol-only 65 km/L for Disc LED; CNG mode separate, no mixed-fuel claim. Rights and exact certification pending. |

Nexon retains the historical NatComm 2022 2020-cohort proxy; not a 2026 measurement. Remaining road-test, cohort, and heavy-truck values cannot be qualified as exact ARAI declarations on that basis. No material hold closure.

## Controlled successor work

After the hackathon, independently review the 37 proposed identity remaps against lineage and method scope, resolve five highlighted chemistry risks and eight aggregate composition cases (overlapping groups), preserve prior metadata, then apply only reviewed changes to a separately staged successor. Recompute the full fingerprint, verify all 100 graphs and all 103 HTTP scenarios plus strict evidence counts. The accepted release remains frozen. Public activation and historical cleanup are not authorized here.
