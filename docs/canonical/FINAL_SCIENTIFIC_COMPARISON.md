# Final Scientific Comparison, Breakeven, and Tornado Sensitivity

**Dataset:** `mobius-canonical-candidate-v1` (`canon-2026-v1`)  
**Scenario:** `lifetime_km = 150000`, `years = 15`, `grid_scenario = constant`, `blend = E0`, `occupancy = 1.0`, `battery_replacement = 0`, `cell_country = IN`, `validation_mode = HACKATHON`.

## 1. Verified Pairwise BEV vs. ICE/CNG Comparisons (8 Subcategories)

All 8 comparable subcategories executed end-to-end with `comparable = True`, finite seven-stage emissions, breakeven analysis, and tornado sensitivity varying the actual vehicle-scoped resolved parameters (`lifetime_km`, `grid_ef`, `fe_test`, etc.):

| Subcategory | EV Vehicle | ICE / CNG Vehicle | EV − ICE (`kg CO2e`) | Breakeven Outcome | Breakeven Distance (`km`) | Within Lifetime | Top Tornado Driver |
|---|---|---|---:|---|---|---:|---|
| `2W_MOTORCYCLE` | Ola Electric Roadster X 4.5 kWh | Bajaj Freedom 125 NG04 (`ICE_PETROL`) | `-5008.4131` | `ev_lower_beyond_d` | `13891.35` | `True` | `lifetime_km` |
| `2W_SCOOTER` | Ather Energy 450S 2.9 kWh | Honda Activa 6G STD (`ICE_PETROL`) | `-5001.3221` | `ev_lower_beyond_d` | `13518.19` | `True` | `lifetime_km` |
| `3W_PASSENGER` | Mahindra Treo HRT 7.37 kWh | Bajaj RE Compact 4S (`CNG`) | `-3085.8323` | `ev_lower_beyond_d` | `48322.39` | `True` | `lifetime_km` |
| `CAR_COMPACT_SUV` | Mahindra XUV400 EL Pro 39.4 kWh | Citroen Basalt Max 1.2L (`ICE_PETROL`) | `+9747.6924` | `ev_never_lower` | `None` | `None` | `lifetime_km` |
| `CAR_HATCHBACK` | Citroen eC3 Shine 29.2 kWh LFP | Citroen C3 Feel 1.2L (`ICE_PETROL`) | `-6977.9294` | `ev_lower_beyond_d` | `38065.77` | `True` | `lifetime_km` |
| `CAR_MUV` | BYD eMAX 7 Superior 71.8 kWh | Renault Triber RXZ 1.0L (`ICE_PETROL`) | `-28.4065` | `ev_lower_beyond_d` | `149544.33` | `True` | `lifetime_km` |
| `CAR_SEDAN` | BYD Seal Performance AWD 82.56 kWh | Honda Amaze 3rd Gen ZX (`ICE_PETROL`) | `+7127.0547` | `ev_lower_beyond_d` | `1146690.50` | `False` | `grid_ef` |
| `CAR_SUV` | BYD Atto 3 Superior 60.48 kWh | Honda Elevate ZX 1.5L (`ICE_PETROL`) | `+9919.8497` | `ev_never_lower` | `None` | `None` | `lifetime_km` |

## 2. Hydrogen (`FCEV`) Boundary & Conditional Comparison

- Fresh `HACKATHON` execution for **Tata Motors Starbus H2 FCEV 12m** and **Toyota Mirai Hydrogen FCEV (India Pilot)** fails closed because `mobius.parameter` contains only partial US WTG/delivery factors (`research-canonical-h2-us-smr-wtg-co2e = 9.3`, `research-canonical-h2-us-pem-electricity = 55.5`, `research-canonical-h2-us-tube-trailer-loading-co2e = 0.8`, `research-canonical-h2-us-pipeline-loading-co2e = 0.3`, `research-canonical-h2-us-pipeline-station-co2e = 1.2`), which are never summed automatically.
- With an explicit scenario assumption (`h2_wtt_kg_co2e_per_kg = 10.5`), **Toyota Mirai Hydrogen FCEV (India Pilot)** resolves `fe_test = 115.872768 km/kg` (`research-canonical-mirai-2024-us-xle-economy`, emitting `FOREIGN_MARKET_ECONOMY_PROXY`) and yields `29988.6359 kg CO2e`.
