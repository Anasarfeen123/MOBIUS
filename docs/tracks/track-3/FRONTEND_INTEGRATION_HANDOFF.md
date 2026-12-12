# Track 3 frontend integration handoff

1. Use a same-origin proxy to the live API. During local development, set `VITE_API_PROXY` to the API origin and `VITE_DATA_MODE=live`. Probe `/health`. Show database and engine readiness separately.
2. Call `/api/v1/internal/session` and use the login form for authorized research. Keep the research token out of browser storage and the frontend build. Clear restricted state on logout or authorization loss.
3. Load taxonomy, accessible versions and variants for the exact selected label. Clear inputs and fetched objects when the label changes. The variant UUID identifies the dataset-scoped record and differs from the stable grouping identity.
4. Load coverage and composition by variant UUID, and parameters by selected label. Use coverage with the serialized scenario for model-specific validation. Draft assumptions remain explicit. A partial inventory or a reference-only version cannot confer production eligibility.
5. Submit `RunCreate` for each chosen variant. Retain the returned run UUIDs and poll status until terminal. Show actionable policy and validation errors and stop polling completed or failed runs.
6. Read stored results by run UUID. Use returned stages, uncertainty and source metadata. Distinguish the lifetime average from the running slope. Use comparison and tornado for the same pair of finished runs. Render indeterminate breakeven as unavailable and keep partial-inventory warnings visible.
7. Resolve citation source UUIDs via the source endpoint, retaining observation-specific locators. Treat an empty or withheld value, hidden source and transient request failure as distinct states.
8. Retrieve historical results by their stored IDs. Use the original result dataset label and snapshot hash after switching the UI dataset. A rerun returns a new ID, and can report that the historical engine or method is unavailable.
9. The Owner section requires a separate password submission in the authorized research session. Configure a pinned private package with `MOBIUS_OWNER_CATALOGUE_DIRECTORY` and a distinct server-only `MOBIUS_OWNER_CATALOGUE_TOKEN`. The client passes the owner token in `X-Mobius-Owner-Token` for that request. Keep this header out of proxy logs.
10. Keep research and synthetic output labels and export gates. Use the anonymous snapshot path for public downloads. Manual stored run IDs are the current historical lookup workflow.

See the [contract](FINAL_API_CONTRACT.md) and [change register](API_CONTRACT_CHANGELOG.md).
