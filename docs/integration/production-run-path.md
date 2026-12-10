# Production run path (NumPy engine)

How a real, non-synthetic run gets from the database to a result, and what each track still has to
supply before the first Nexon run. Code: `api/app/production_model.py` (loading, checks, pinning)
and `ProductionNumpyAdapter` in `api/app/engine_adapter.py` (calculation).

## What happens when a run is queued

1. **Eligibility.** The existing Track 3 checks run unchanged: the dataset is published and not
   synthetic, the vehicle has verified specifications and a mass-balanced composition, every source
   licence permits calculation and display, and the scenario uses only supported options.
2. **Load the product system.** `vehicle_product_system.model_ref` names the vehicle's **root
   process** (reference product: one vehicle) in the same dataset version. The root and every process
   it reaches through explicit `provider_id` links are loaded. Nothing is inferred from names.
3. **Check it.** The run is refused if a process has no reference product, an input has neither a
   provider nor a cut-off, a link leaves the dataset version, a process has a second product output
   (no allocation contract exists), a non-root process has no stage, any of the six stages
   (materials, components, assembly, distribution, maintenance, end of life) is missing, or a
   process models **use**. Use is calculated from equations (2)-(3) with the run's sourced
   parameters, so a modelled use stage would count it twice. Each input's flow and unit must match
   its provider's reference product. **Maintenance is modelled per km** (methodology 2.3): its
   reference product is in `km`, and the root buys exactly 1 km, which the run multiplies by the
   lifetime distance. No other root input may be in `km`, and maintenance and fixed-stage processes
   cannot supply each other.
4. **Check the pin.** The content hash of what the calculation reads (process codes, stages, gas
   basis, GWP set, reference products, inputs, providers, emissions) must equal
   `vehicle_product_system.model_content_sha256`. Sources and quality labels are not part of the
   hash, so correcting a citation does not break a pin; changing an amount does.
5. **Check characterisation.** `vehicle_product_system.characterisation` names a method that must
   be **approved** in `api/app/engine/characterisation.toml`, with a factor for every emission flow
   in matching units. A process reporting CO2e is accepted only if its `gwp_set` is one the method
   lists in `accepts_co2e_gwp_sets`. AR5 and AR6 are never mixed (methodology section 3).
6. **Snapshot.** The product system and the factor set are stored in the run snapshot, so the run is
   reproducible from the snapshot alone.
7. **Calculate** (in the isolated worker process). Track 2's `NumpyEngine.calculate_inventory` and
   `characterize_inventory` solve the system for one vehicle. Each process's contribution goes to
   its stage. Negative contributions are allowed only in end of life: they are reported as
   `eol_credit_kg_co2e`, below zero and outside the total (cut-off). Any other negative
   contribution refuses the run. Use = equations (2)-(3) per year.
8. **Result.** `fixed_kg_co2e` = the modelled stages except maintenance; `per_km_kg_co2e` =
   (use + maintenance) ÷ lifetime. Every
   input row is one process with its own citation; use cites the grid or fuel factor.
   Sensitivity varies only parameters the calculation reads (`BOUND_PARAMETERS`).

`GET /health` lists what is still missing in `production_blockers`, and the website shows it in the
top bar and beside the Run button.

## Before the first real run

| Needed | Owner | State on 8 Dec |
|---|---|---|
| Run the API with `MOBIUS_ENGINE=numpy` (the openLCA IPC path is not connected to the run queue) | Track 2 decides; Track 5 sets it in compose | default is still `openlca` |
| Root process per Nexon with explicit providers for all six stages; every linked input carries `required_boundary_tag` (rule V2) | Track 2 | none: the 44 processes in `data/records` are standalone factors with no links |
| Records for the stages with no process yet: assembly, maintenance (per km) and end of life | Track 1 | none loaded; the Nexon plant, tyre and fluid records are empty |
| CO2e records on one declared GWP basis, or that basis accepted by an approved method | Track 1 | 10 of 22 CO2e records are AR6 (EF 3.1); the LFP battery, primary aluminium and copper are not confirmed |
| Approve a method in `characterisation.toml` (`status = "approved"`, `approved_by`, `approved_on`) | Track 2 with Track 1 | `IPCC-AR6-GWP100` remains the historical 2021 identifier; `IPCC-AR6-GWP100-2021` and `IPCC-AR6-GWP100-ERRATA-2025` are proposed and not approved |
| Nexon variants with verified specifications, mass-balanced composition and a vehicle source | Track 3 (ingest), Track 1 (verify) | drafts in `data/staging`, not loaded |
| Pin each vehicle: `engine = numpy-fallback`, `engine_version` = `numpy-<library version>`, `model_ref` = root code, `model_content_sha256` from the command below | Track 3 | none pinned |
| Publish the dataset version | Track 1 | all versions are drafts |
| Production profile: `battery_ef` is still a required BEV parameter, but the battery is now inside the product system. It is required but never read, and sensitivity leaves it out | Track 3 | to decide |

## Pinning a product system

Load the dataset, then print the hash after the same checks a run makes:

```
uv run --project api python -m app.production_model \
  --database-url "$MOBIUS_DATABASE_URL" --dataset-version seed-v0.6 --root nexon-ev-vehicle
```

It prints `model_content_sha256` to store on the vehicle's `vehicle_product_system` row (for
example through `VariantDraft.model_content_sha256` in `app/vehicle_ingest.py`). If the product
system is incomplete, it prints the reason instead.

## Tests

- `api/tests/test_production_numpy_adapter.py`: a nine-process system whose stages, credit and use
  can be checked by hand, plus every refusal.
- `api/tests/validation/test_production_run_path.py`: publishes a test dataset through the real
  publish guards, pins it, queues a run through the API and checks the result; a stale pin and an
  unapproved method are refused. All values are test values in a `test-` dataset.
