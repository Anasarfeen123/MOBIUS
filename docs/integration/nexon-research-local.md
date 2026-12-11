# Nexon research dataset handoff

Ask Track 3 for the authorized PostgreSQL custom-format backup. Use
`mobius_20261208_185652.dump` for the current browser benchmark on
`nexon-research-scenario-20261208-v3`. The Track 3 handoff records this SHA-256:

```
ce077f9168caa1d5c15d4640b34d94ac73fecffdc7acb0b3837dec139fe42529
```

Keep the backup under `${MOBIUS_BACKUP_DIR:-${MOBIUS_PRIVATE_DIR:-$HOME/mobius-private}/backups}`.
The earlier `mobius_20261208_131336.dump` contains the post-0019 v2 dataset, its two model
pins and historical snapshots. Its SHA-256 is
`2347e6e80093ae5e845534058374589b4ac2906df9f36ab09a9d105ee6ffed5e`.
The pre-v2 `mobius_20261208_103216.dump` predates those records. Forward migrations preserve
v2 for browsing, and the browser benchmark selects v3 for calculations.
[Track 3 database consolidation notes](../tracks/track-3/DATABASE_CONSOLIDATION.md)

Verify the digest and restore into a fresh database for an existing authorized deployment. A
fresh database preserves the deployment's current database and makes verification possible
before an operator switches its connection. The v3 dump includes migrations through 0021.
Apply any later migrations before switching the deployment.

```bash
backup="${MOBIUS_BACKUP_DIR:-${MOBIUS_PRIVATE_DIR:-$HOME/mobius-private}/backups}/mobius_20261208_185652.dump"
printf '%s  %s\n' ce077f9168caa1d5c15d4640b34d94ac73fecffdc7acb0b3837dec139fe42529 "$backup" |
  sha256sum -c -
```

After the checksum reports `OK`, create local settings for a dedicated Compose project.
Choose unused loopback ports if either default below is taken.

```bash
umask 077
if [ ! -e .env.nexon-local ]; then
  cat > .env.nexon-local <<'ENV'
POSTGRES_DB=mobius_nexon
POSTGRES_PORT=127.0.0.1:55439
API_PORT=127.0.0.1:8003
MOBIUS_ENGINE=numpy
MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true
MOBIUS_ALLOW_RESEARCH_CHARACTERISATION=true
ENV
  printf 'MOBIUS_INTERNAL_ACCESS_TOKEN=%s\n' "$(openssl rand -hex 32)" >> .env.nexon-local
fi

nexon_compose() { docker compose -p mobius-nexon-local --env-file .env.nexon-local "$@"; }
nexon_compose up -d --wait postgres
nexon_compose exec -T postgres pg_restore -U mobius -d mobius_nexon \
    --no-owner --no-privileges --single-transaction --exit-on-error < "$backup" || exit 1
for migration in db/migrations/*.sql; do
  migration_name=${migration##*/}
  (( 10#${migration_name%%_*} > 21 )) || continue
  nexon_compose exec -T postgres psql -U mobius -d mobius_nexon -v ON_ERROR_STOP=1 \
    < "$migration" || exit 1
done
nexon_compose exec -T postgres psql -U mobius -d mobius_nexon -v ON_ERROR_STOP=1 <<'SQL'
SELECT d.label, count(v.id) AS variants, count(p.model_content_sha256) AS pins
FROM mobius.dataset_version d
LEFT JOIN mobius.vehicle_variant v ON v.dataset_version_id = d.id
LEFT JOIN mobius.vehicle_product_system p ON p.variant_id = v.id
WHERE d.label = 'nexon-research-scenario-20261208-v3'
GROUP BY d.label;
SELECT to_regprocedure('mobius.is_exact_verified_vehicle_spec(jsonb,text,text,text,text,boolean)');
SQL
```

Expect two variants and two pins, and a non-empty specification predicate. If the dedicated
project already has data, use a new Compose project and unused loopback ports for a fresh restore.
A public deployment continues to show eligible published datasets.

## Open the local simulation

On an authorized development machine, run the existing Vite app on loopback port 5173.
Its existing loopback proxy authorizes requests from the local browser. Direct API requests
still require the internal token. Keep the API and database bound to loopback as well.

```bash
nexon_compose up -d --wait postgres api
(
  set -a
  . ./.env.nexon-local
  set +a
  export MOBIUS_DEV_AUTO_PROXY_TOKEN=1 VITE_API_PROXY="http://$API_PORT"
  npm --prefix web run dev -- --host 127.0.0.1 --port 5173 --strictPort
)
```

Open [the simulation](http://127.0.0.1:5173/app?data=live) and select
`nexon-research-scenario-20261208-v3` with the 1.2L Revotron 6MT and 45 kWh LFP variants.
The real simulation opens on the **E0 operational benchmark**. Choose an eligible research
dataset to try E0 or E20 full-chain scenarios. Coverage checks verify the required fuel-cycle
evidence before enabling a run.

To run the opt-in browser test, keep auto-proxy token injection off so the test can verify
sign-in and sign-out. Load the local token from the environment file without printing it.

```bash
(
  . ./.env.nexon-local
  export MOBIUS_TEST_INTERNAL_TOKEN="$MOBIUS_INTERNAL_ACCESS_TOKEN"
  export MOBIUS_DEV_AUTO_PROXY_TOKEN=0 VITE_API_PROXY="http://$API_PORT"
  export MOBIUS_RESEARCH_BROWSER=1
  cd web && npx playwright test
)
```

## Rebuild from authorized inputs

The existing builder needs the reconciled `nexon-pair-candidate-20261208` database version,
which is based on `track13-scientific-20261207` from Susnata Mandal (Track 1) and Udarsh.
It also requires these byte-pinned inputs.

| Input | Expected location |
|---|---|
| `JK_UX_ROYALE_EPD_2026.pdf` | `data/private/track13-provider-integration-20261207/source_documents/` |
| `sfc-india-may2025.pdf` | `${MOBIUS_PRIVATE_DIR:-$HOME/mobius-private}/` |

The JK Tyre EPD is available from the publisher. [EPD International download](https://api.prod.environdec.com/api/v1/EPDLibrary/Files/EPDs/0327df02-f8c3-4bb2-cc48-08ddc294eaef/Documents)

[The private archive replay script](../../scripts/replay_research.py) lists the expected ZIP
filenames and SHA-256 digests. It requires an existing scientific draft. Once the reconciled
candidate and source files are present, [the Nexon builder](../../scripts/build_nexon_research_scenario.py)
validates hashes and defaults to a dry run. For a new build, use
`--target-label nexon-research-scenario-20261208-v2` against an authorized build database
configured via `MOBIUS_DATABASE_URL`. If the label already exists with different inputs,
use the builder's versioning workflow. [The research runner](../../scripts/run_nexon_research_scenario.py)
provides CLI benchmarks and replay checks.

The mixed-GWP method supports exploratory internal research. Validated production requires
publication, an approved characterisation method, exact variant evidence, source-backed
mass-balanced compositions, valid pins, and redistribution rights. Track 1 and Track 2
own method approval. Track 1 and Track 3 own evidence verification and ingestion. Track 2
owns model review.
