# Assemble the real Nexon candidate

The calculation API resolves parameters, processes, and vehicle specifications
within the same dataset version. The expanded scientific and 2026 metadata
drafts are currently separate. The assembly script addresses this structural
gap without modifying either source draft.

Preview first, against a confirmed disposable PostgreSQL database:

    uv run --project api python scripts/assemble_nexon_candidate.py \
      --confirm-disposable-db

For a deliberate new candidate use the same command with --apply. The target
label must not exist. Defaults are the reported Track 1/3 scientific draft,
2026 metadata draft, and nexon-pair-candidate-20261208. A new candidate is
intentional versioning, not a new DB or public production release.

The script copies the full scientific inventory, the two exact Nexon variants,
their actual available specifications and compositions, remaps all
version-specific UUIDs, and preserves shared sources and licences. It rejects
cross-version providers, missing exact variants, and boundary violations.
It performs no publication, no private-reference imports, no fake component
or missing data synthesis, and no product-system reuse across versions.
Existing versions and runs remain intact. An existing target is refused;
inspect it instead of overwriting it. Use a fresh candidate label after a
deliberate later scientific revision. The actual blocker count is returned.

The missing BOM, vehicle-specific use, assembly, freight, maintenance, EOL,
licence and GWP evidence must still be resolved. Track 2 must generate and
validate a content-pinned product system for the actual candidate version.
