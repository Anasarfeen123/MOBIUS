# Canonical Comparison Specification

Tool: `scripts/compare_canonical_datasets.py`

## Compared Dimensions

1. **Vehicle identity & category coverage:** `make|model|variant|powertrain_code`, `segment_code`, `subcategory_code`.
2. **Specifications & provenance:** `value`, `unit_symbol`, `effective_disposition`, `source_citation`, `has_registered_document`.
3. **Material composition & mass balance:** `v_composition_balance.within_tolerance`, `kerb_weight_kg`.
4. **Lifecycle graph & product-system pins:** `engine`, `model_ref`, `model_content_sha256`, `cutoff_count`.
5. **Parameters & emission factors:** `base_value`, `unit_symbol` (e.g., `grid_ef`, `grid_coal_share`).
6. **Calculation results:** 7-stage totals, `eol_credit_kg_co2e`, sensitivity, breakeven, and historical `calc_run` snapshot compatibility.

## Tolerance Rules

- **Identical models:** `|delta_total| <= 1e-6 kg CO2e` and matching `model_content_sha256`.
- **Documented scientific corrections (e.g., CR-15/17 basis quarantine or new category additions):** Explained differences are reported separately from unexpected regressions.
