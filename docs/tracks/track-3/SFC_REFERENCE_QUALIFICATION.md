# Freight reference source check

The official SFC India May 2025 report's page 6 road WTW column was visually
checked against the ten archived class/fuel defaults. Page 4 text confirms
the eleventh historical mixed rail total. The native report uses the European
WTT uplift and Indian load/empty running assumptions; these are not actual
Nexon distribution data. No public rights granted and no production providers
approved. The PDF could not be downloaded in the review environment.

Download the exact original privately from the official source URL:
https://smart-freight-centre-media.s3.amazonaws.com/documents/India_Default_GHG_Emission_Values_SFC_INDIA_V1_3.pdf

Then use:
    uv run --project api python scripts/qualify_sfc_references.py --pdf ~/mobius-private/sfc-india-may2025.pdf --confirm-disposable-db

If all eleven match, apply with --apply --accept-source-checks. The script
checks source identity, exact archived row, unit, scope, locator, native
table values, reference-only status and source permissions; it preserves
the immutable observations and adds the actual source fingerprint.
A mismatch aborts the transaction; never force a verification.
