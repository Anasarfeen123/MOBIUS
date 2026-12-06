# Contributing to MOBIUS

Five equal tracks, one repository. Read [docs/team-charter.md](docs/team-charter.md) first.

## Setup

```bash
cp .env.example .env
make up migrate seed       # stack in Docker
cd api && uv sync --extra engine   # backend dev deps; the engine tests need olca-schema
cd web && npm install      # frontend dev deps
pre-commit install         # optional but recommended
```

## Branches and commits

- `main` is always demo-able. Never push directly; open a PR.
- Branch names: `t<track>/<short-topic>`, e.g. `t2/ipc-roundtrip`, `t4/scenario-picker`, `data/t1-cea-v22`.
- Commit messages: imperative mood, prefixed with scope: `db:`, `engine:`, `api:`, `web:`, `data:`, `docs:`, `infra:`, `ci:`.
  Example: `db: block UPDATE on published dataset_version rows`.

## Pull requests

- One approval from a **different track** than the author's. CI must be green.
- PRs that change the API contract must update `docs/api-contract.md`, the Pydantic models and `web/src/api/types.ts` together, and need approvals from Track 3 **and** Track 4.
- PRs that change table names after the Day 1 freeze need Track 1's approval.
- Link the issue (`Closes #12`) and tick the PR checklist.
- Merges happen at the 9:30 PM daily sync unless blocking a gate.

## Data records

- One YAML file per record in `data/records/<group>/` (template: `data/records/_template.yaml`).
- Every record needs a source with a **licence record**, a page/table **locator**, a confirmed **unit** and **boundary**, and all **six quality fields**.
- **Never commit source documents.** Put them in `data/sources/` (git-ignored) and record their SHA-256.
- A record becomes `verified` only after the reviewing track has read the value from the primary source (review ring 1 → 2 → 3 → 4 → 5 → 1). Use the *Data record* issue template.
- AI-proposed values are drafts until two members verify them.
- Wrong published values go through the [corrections register](docs/corrections-register.md), never an in-place edit.

## Code standards

| Area | Rules |
|---|---|
| Python (`api/`) | Python 3.12, ruff (lint + format), mypy strict on `app/`, pytest. Type every public function. |
| TypeScript (`web/`) | Strict TS, ESLint, Vitest + Testing Library. No `any` in API types. |
| SQL (`db/`) | New numbered migration per change (`0002_*.sql`); never edit a merged migration. Wrap in a transaction. |
| Tests | Bug fix → regression test. Acceptance checks use `@pytest.mark.check("Vnn")`. |

## Scope rule

Follow the build priority in [docs/roadmap.md](docs/roadmap.md#build-priority-if-time-runs-short). No work on Tier C calculations or extra impact categories before V1–V18 and the live source-correction demo are verified.
