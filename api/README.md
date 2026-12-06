# mobius-api

FastAPI service for MOBIUS. Owners: Track 3 (API, sensitivity, snapshots) and Track 2 (`app/engine/`).

```bash
uv sync --extra engine      # install deps; the engine tests need olca-ipc/olca-schema (plain `uv sync` runs the API)
uv run uvicorn app.main:app --reload
uv run pytest               # unit tests
uv run pytest tests/validation -rs   # V1–V18 acceptance suite status
uv run ruff check . && uv run mypy app
```

| Module | Purpose | Owner |
|---|---|---|
| `app/main.py` | App factory, routers, error envelope | Track 3 |
| `app/config.py` | Settings from `MOBIUS_*` env vars | Track 3 |
| `app/provenance/` | Canonical JSON, SHA-256 snapshots, UUIDv5 IDs | Track 3 / Track 1 |
| `app/calc/` | Reference equations (1)–(4) for hand checks V10, V14 | Track 3 |
| `app/engine/` | Engine interface, openLCA IPC adapter, NumPy fallback | Track 2 |
| `app/routers/` | `/health`, `/api/v1/...` | Track 3 |
| `tests/validation/` | V1–V18 acceptance checks | per docs/validation.md |
