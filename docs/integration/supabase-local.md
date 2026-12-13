# Run the local site against the hosted Supabase database

Use this to see the hosted data in the local site without changing it.

## Logins

| Login | What the app can do with it |
|---|---|
| `mobius_audit_ro` | Read only. It has no write grant on any table. Row security shows only the published, allow-listed dataset (`seed-v0.1`: 17 processes, 14 parameters, no vehicles). Runs can't be submitted. |
| `mobius_runtime` | The API's normal login. Reads the public catalogue and writes the run queue. Ask Track 3 for it. |
| A `mobius_team_researcher` login | Also sees the draft research datasets, including the Nexon pair. Ask Track 3; it needs the internal research token as well. |

Credentials never go in the repo, chat or `.env`. Keep the connection string in a private file:

```sh
mkdir -p ~/.config/mobius && chmod 700 ~/.config/mobius
# One line, session pooler on port 5432:
# MOBIUS_DATABASE_URL=postgresql+psycopg://<login>.<project-ref>@<region>.pooler.supabase.com:5432/postgres?sslmode=require
chmod 600 ~/.config/mobius/supabase.env
```

## Start the API and site

```sh
cd api
set -a; . ~/.config/mobius/supabase.env; set +a
MOBIUS_DATABASE_POOL_SIZE=4 MOBIUS_DATABASE_MAX_OVERFLOW=0 \
PGOPTIONS="-c default_transaction_read_only=on" MOBIUS_ENGINE=numpy \
  uv run uvicorn app.main:app --host 127.0.0.1 --port 8792

cd ../web
VITE_API_PROXY=http://127.0.0.1:8792 npx vite --port 5212
```

Open http://localhost:5212/app?data=live.

- **Pool size.** Supabase limits each login to a few connections (5 for the audit login). Without the pool settings, parallel page requests above the limit fail with `503 DATABASE_UNAVAILABLE`. With them, extra requests wait for a free connection.
- **Read-only session.** `PGOPTIONS` makes every session read-only, whatever the login. With a read-only login, the run worker logs a failed poll every few seconds; that's expected.
- **Speed.** The pooler is in Seoul (`ap-northeast-2`). The first connection takes about 7 s and each query about 0.4 s, so the first page load is slow.

## Checking the schema

`db/audit_supabase_schema.sql` needs `psql`. Without a local install, run it in a container:

```sh
docker run --rm -e DBURL -v "$PWD/db/audit_supabase_schema.sql:/a.sql:ro" postgres:17 \
  sh -c 'psql "$DBURL" -X -f /a.sql' > hosted-schema-audit.txt
```

Here `DBURL` is the same connection string with `postgresql://` in place of `postgresql+psycopg://`.

On 13 Dec 2026 the hosted schema had every table and view from `main` (through migration 0033). It also had ten private tables and views from the quarantine and evidence-ledger overlays, which `main` doesn't create.
