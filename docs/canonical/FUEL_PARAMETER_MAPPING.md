# Fuel-Specific Parameter Mapping & Unit Conversions

The canonical candidate `mobius-canonical-candidate-v1` contains 131 parameters across multiple fuels. `resolve_scoped_parameters()` isolates fuel factors strictly by `powertrain_code`:

| Powertrain | Effective `density` | Effective `ncv` | Effective `ef_fuel` | Conversions Applied |
|---|---|---|---|---|
| `ICE_PETROL`, `HEV`, `FFV`, `PHEV` | `petrol_density` (`747.5 kg/m3`) -> fallback `density` | `petrol_ncv` (`44.3 MJ/kg`) -> fallback `ncv` | `petrol_co2_ef` (`69300 kg CO2/TJ`) -> fallback `ef_fuel` | `kg/m3 -> kg/L` (`* 0.001`), `kg CO2/TJ -> kg CO2/GJ` (`* 0.001`) |
| `ICE_DIESEL` | `diesel_density` (`827.5 kg/m3`) | `diesel_ncv_india_ghgpi` (`43.0 MJ/kg`) | `research-canonical-diesel-combustion-co2` (`74100 kg CO2/TJ`) | `kg/m3 -> kg/L` (`* 0.001`), `kg CO2/TJ -> kg CO2/GJ` (`* 0.001`) |
| `CNG` | *(not used; economy in `km/kg`)* | `cng_ncv_india_ghgpi` (`48.0 MJ/kg`) | `research-canonical-cng-combustion-co2` (`56100 kg CO2/TJ`) | `kg CO2/TJ -> kg CO2/GJ` (`* 0.001`) |
| `BEV` | *(grid/charging)* | *(grid/charging)* | `grid_ef` (`0.675 kg CO2/kWh`) | `energy_consumption_wh_per_km` -> `1000.0 / val` (`km/kWh`); `eta_chg` & `lambda_td` applied once |
| `FCEV` | *(mass economy `km/kg`)* | *(hydrogen WTT)* | `h2_wtt_kg_co2e_per_kg` / `h2_ef` | Must use `kg CO2e/kg H2`; fails closed if missing |

## Safeguards

- Diesel and CNG never fall back to petrol or generic `density`/`ncv`/`ef_fuel`.
- `research-canonical-diesel-wtt-co2e` (`16400 kg CO2e/TJ`) is preserved as CO2e and never mixed into combustion-only CO2 `ef_fuel`.
- `gasoline_wtt_g_co2e_per_mj` (`17.3 g CO2e/MJ`) is used only in `full_chain=True` petrol-family boundary mode and never double-counted with `petrol_wtt_upstream` (`0.64 kg CO2e/L`).
- E20 remains governed by `fuel_boundary.py`'s explicit blend contract.
