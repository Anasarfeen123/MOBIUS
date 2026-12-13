# Final Scientific Comparison, Breakeven, and Tornado Sensitivity

**Dataset:** `mobius-canonical-candidate-v1` (`canon-2026-v1`)  
**Scenario:** `lifetime_km = 150000`, `years = 15`, `grid_scenario = constant`, `blend = E0`, `occupancy = 1.0`, `battery_replacement = 0`, `cell_country = IN`, `validation_mode = HACKATHON`.

## 1. Verified Pairwise BEV vs. ICE Comparisons (`CAR` Subcategories)

All 4 comparable `CAR` subcategories executed end-to-end with `comparable = True`, finite seven-stage emissions, breakeven analysis, and 8-bar tornado sensitivity varying the actual vehicle-scoped resolved parameters (`lifetime_km`, `grid_ef`, `fe_test`, etc.):

| Subcategory | EV Vehicle | ICE Vehicle (`ICE_PETROL`) | EV − ICE (`kg CO2e`) | Breakeven Outcome | Breakeven Distance (`km`) | Within Lifetime | Top Tornado Driver |
|---|---|---|---:|---|---|---:|---|
| `CAR_COMPACT_SUV` | MG Motor Windsor EV Essence 37.9 kWh | Citroen Basalt Max 1.2L PureTech 110 AT | `+9687.8491` | `ev_never_lower` | `None` | `None` | `lifetime_km` |
| `CAR_HATCHBACK` | Citroen eC3 Shine 29.2 kWh LFP | Citroen C3 Feel 1.2L PureTech 82 MT | `-6977.9294` | `ev_lower_beyond_d` | `38065.77` | `True` | `lifetime_km` |
| `CAR_SEDAN` | Tata Motors Tigor.ev XZ+ Lux 26 kWh | Honda Cars India Amaze 3rd Gen ZX 1.2L i-VTEC CVT | `+40.6568` | `ev_lower_beyond_d` | `155685.69` | `False` | `grid_ef` |
| `CAR_SUV` | Tata Motors Harrier.ev 65 kWh RWD | Hyundai Creta SX 1.5L MPi Petrol MT | `-12988.0714` | `ev_lower_beyond_d` | `39737.61` | `True` | `lifetime_km` |

## 2. Hydrogen (`FCEV`) Boundary & Conditional Comparison

- Fresh `HACKATHON` execution for **Tata Motors Starbus H2 FCEV 12m** and **Toyota Mirai Hydrogen FCEV (India Pilot)** fails closed because `mobius.parameter` contains only partial US WTG/delivery factors (`research-canonical-h2-us-smr-wtg-co2e = 9.3`, `research-canonical-h2-us-pem-electricity = 55.5`, `research-canonical-h2-us-tube-trailer-loading-co2e = 0.8`, `research-canonical-h2-us-pipeline-loading-co2e = 0.3`, `research-canonical-h2-us-pipeline-station-co2e = 1.2`), which are never summed automatically.
- With an explicit scenario assumption (`h2_wtt_kg_co2e_per_kg = 10.5`), **Toyota Mirai Hydrogen FCEV (India Pilot)** resolves `fe_test = 115.872768 km/kg` (`research-canonical-mirai-2024-us-xle-economy`, emitting `FOREIGN_MARKET_ECONOMY_PROXY`) and yields `29988.6359 kg CO2e`.
