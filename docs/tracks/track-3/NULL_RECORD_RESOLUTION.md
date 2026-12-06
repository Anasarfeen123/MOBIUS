# Nine null-valued draft records

The final external search and nine recovered NMC811 workbooks did **not** resolve any of these nine required quantities. The recovered workbooks supply a different chemistry and ecoinvent-derived modeled cumulative inventories; the new LFP studies supply battery production factors, not Nexon plant assembly, logistics, tyre, fluids or service schedules. All nine remain null and excluded by the loader in `final-lfp-20261206`.

Checked against the actual nine YAML placeholders on 6 December 2026. None was replaced with a different boundary or a zero. These placeholders are excluded by the loader.

| Code | Required quantity and boundary | Evidence inspected | Resolution |
| --- | --- | --- | --- |
| `assembly-electricity-nexon-plant` | Nexon assembly electricity, kWh/vehicle, gate to gate | Supplied library scan; no plant and variant allocation identified | Missing plant-specific allocation |
| `assembly-thermal-nexon-plant` | Nexon assembly thermal energy, MJ/vehicle, gate to gate | Supplied library scan; no plant and variant allocation identified | Missing plant-specific allocation |
| `logistics-rail-freight-factor` | kg CO2e/tonne-km, well to wheel | *India Specific Rail Transport Emission Factors*, PDF p. 8, printed p. 7, reports a 2014–15 freight CO2 factor, but not the required CO2e well-to-wheel boundary | Boundary and licence unresolved; no substitution |
| `logistics-road-freight-factor` | kg CO2e/tonne-km, well to wheel | *India Specific Road Transport Emission Factors*, PDF p. 12, printed p. 10, gives LDV/MDV/HDV kg CO2 per vehicle-km. PDF p. 14 states tonne-km as an objective; a load factor and upstream emissions are absent from the reported summary | Unit and boundary incompatible |
| `maintenance-fluids` | kg CO2e/vehicle, cradle to gate | Nexon EV owner manual PDF p. 301 identifies brake fluid and coolant reservoirs but gives no production emissions per service life | Factor and variant-specific schedules missing |
| `maintenance-tyres` | kg CO2e/tyre, cradle to gate | ITF/GREET SUV workbook `SUV!B87:B94` contains generic replacement and tyre-weight assumptions, not tyre production emissions | Tyre production factor and permissions missing |
| `distribution_distance_km` | Finished-vehicle transport distance, km | No confirmed variant-specific plant and destination pair | Distance missing |
| `service_interval_km` | Petrol and EV service interval, km | Nexon EV manual maintenance pages require further trim-specific extraction; no supported petrol/EV paired interval established | Intervals missing |
| `tyre_sets_lifetime` | Lifetime tyre-set count | ITF/GREET SUV workbook `SUV!B87:B94` gives a generic model assumption; Nexon applicability and reuse permission unresolved | Nexon-specific or explicit proxy scenario needed |

The rail and road papers are 2015 stakeholder-consultation drafts. The inspected pages do not establish numerical redistribution permission. The ITF workbook's value reuse terms have not been established. Candidate figures from those sources remain outside committed loadable records.

## Additional targeted search in this continuation

Shet, *Life Cycle Analysis (LCA) of Vehicles Powered by Clean Energy: An Indian Perspective* (IIT Guwahati thesis, 2025), PDF pp. 82, 84–89, gives historical Nexon model assumptions, including fluid quantities, a 40,000 km tyre replacement schedule, and a GREET-derived material split. These are not measurements for the 2026 matched variants. PDF p. 87 Table 2.8 reports GREET tyre/rim emissions without a documented tyre model, rubber fraction, or cradle-to-gate CO2e factor for a specified tyre. PDF p. 86 Table 2.6 reports modeled total lifetime oil/fluid emissions, not a cradle-to-gate per-vehicle production factor. The [repository metadata](https://gyan.iitg.ac.in/items/6a131f22-827e-4c04-953a-77135d812642/full) states CC BY-NC-SA 4.0. These are retained as historical comparison evidence; no null quantity is filled from them.

Shanbag and Manjare (2020), PDF pp. 1 and 6–10, study an MRF industrial tyre with a 50 kg functional unit and a gate-to-gate boundary, so their inventory does not supply a Nexon passenger tyre cradle-to-gate kg CO2e/tyre value. Tata Motors Passenger Vehicles FY2025–26 annual report, PDF p. 77, states company-average indirect electricity of 1.30 GJ/vehicle and direct fuel of 0.74 GJ/vehicle. These are stored as separate draft proxy parameters, but neither identifies the Nexon plant or variants; the assembly placeholders remain null. The report's ESG table at PDF p. 571 has an electricity-source breakout that does not reconcile with p. 77, requiring curator review before application.

GIZ India/TERI, *Freight Greenhouse Gas Calculator User Instruction Guide* (2022), PDF p. 26 Table 4, reports 0.05 kg CO2 per payload tonne-km for a 12–16 t diesel truck. Its inputs are diesel combustion CO2, 10 t payload and 5.10 km/L. This was loaded as a separate **combustion-only** draft process. The guide describes a WTW calculator at PDF pp. 18 and 21, but Table 4 does not include a quantified upstream fuel factor or non-CO2 GWP. It therefore cannot fill the `logistics-road-freight-factor` WTW CO2e placeholder.
