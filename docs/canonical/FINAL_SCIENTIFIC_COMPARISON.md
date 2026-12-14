# Final Scientific Comparison, Breakeven, and Tornado Sensitivity

**Dataset:** `mobius-canonical-candidate-v1` (`canon-2026-v1`)
**Scenario:** `lifetime_km = 150000`, `years = 15`, `grid_scenario = constant`, `blend = E0`, `occupancy = 1.0`, `battery_replacement = 0`, `cell_country = IN`, `validation_mode = HACKATHON`.

## 1. Verified Pairwise BEV vs. ICE/CNG Comparisons (8 Subcategories)

The historical screening harness exercised eight BEV versus ICE or CNG subcategories: motorcycle, scooter, passenger three-wheeler, compact SUV, hatchback, MUV, sedan, and SUV. It checked finite seven-stage results, comparison, breakeven, and tornado sensitivity with scoped inputs. Pair-specific numerical outputs and rankings are retained in the authorized archive. Current suitability gates control what can be concluded from each comparison.

## 2. Hydrogen (`FCEV`) Boundary & Conditional Comparison

- Fresh `HACKATHON` execution for **Tata Motors Starbus H2 FCEV 12m** and **Toyota Mirai Hydrogen FCEV (India Pilot)** fails closed because `mobius.parameter` contains only partial US WTG/delivery factors, which are never summed automatically.
- With an explicit scenario assumption (`h2_wtt_kg_co2e_per_kg = 10.5`), **Toyota Mirai Hydrogen FCEV (India Pilot)** resolves `fe_test = 115.872768 km/kg` (`research-canonical-mirai-2024-us-xle-economy`, emitting `FOREIGN_MARKET_ECONOMY_PROXY`).
