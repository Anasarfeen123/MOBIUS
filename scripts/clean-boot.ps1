# MOBIUS clean boot for Windows (no make / bash needed). Owner: Track 5.
#
# Starts postgres + api (+ web), applies db/migrations in order, loads db/seeds,
# then prints the API health and row counts.
#
# Usage (from the MOBIUS folder):
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1            # normal start
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe      # delete the database volume first
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -NoWeb     # skip the website container
#
# -Wipe deletes the local database volume (docker compose down -v). Use it only
# when you want a fresh database.
#
# NOT included yet: loading the YAML records (seed-v0.1). Track 1 has to confirm the
# loader + publish commands first. See the TODO near the end.
#
# Assumes the default POSTGRES_USER / POSTGRES_DB (both "mobius") from .env.example.

param(
    [switch]$Wipe,
    [switch]$NoWeb
)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Fail($message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

# 1. Docker must be running
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Fail "Docker is not running. Start Docker Desktop and wait until the engine is running."
}

# 2. .env
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

# 3. Optional wipe
if ($Wipe) {
    Write-Host "Wiping containers and the database volume..."
    docker compose down -v
    if ($LASTEXITCODE -ne 0) { Fail "docker compose down -v failed" }
}

# 4. Start services
$services = @("postgres", "api")
if (-not $NoWeb) { $services += "web" }
Write-Host "Starting: $($services -join ', ') ..."
docker compose up -d --build @services
if ($LASTEXITCODE -ne 0) { Fail "docker compose up failed" }

# 5. Wait for postgres to be healthy
Write-Host "Waiting for postgres to be healthy..."
$healthy = $false
for ($i = 0; $i -lt 60; $i++) {
    $id = docker compose ps -q postgres
    if ($id) {
        $state = docker inspect -f "{{.State.Health.Status}}" $id
        if ($state -eq "healthy") { $healthy = $true; break }
    }
    Start-Sleep -Seconds 2
}
if (-not $healthy) { Fail "postgres did not become healthy within 2 minutes" }

# 6. Migrations (skipped if the schema is already there)
$present = docker compose exec -T postgres psql -U mobius -d mobius -tAc "select to_regclass('mobius.dataset_version') is not null"
if ("$present".Trim() -eq "t") {
    Write-Host "Schema already present: skipping migrations (use -Wipe for a clean rebuild)."
} else {
    Write-Host "Applying migrations..."
    foreach ($f in (Get-ChildItem "db\migrations\*.sql" | Sort-Object Name)) {
        Write-Host "  $($f.Name)"
        docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/migrations/$($f.Name)"
        if ($LASTEXITCODE -ne 0) { Fail "Migration failed: $($f.Name)" }
    }
}

# 7. Seeds (idempotent)
Write-Host "Loading seeds..."
foreach ($f in (Get-ChildItem "db\seeds\*.sql" | Sort-Object Name)) {
    Write-Host "  $($f.Name)"
    docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/seeds/$($f.Name)"
    if ($LASTEXITCODE -ne 0) { Fail "Seed failed: $($f.Name)" }
}

# TODO (Track 1 to confirm): load the YAML records into the database, then publish seed-v0.1.
#   The Makefile target `load-records` runs: python -m app.provenance.loader --version seed-v0.1 ...
#   but that creates a DRAFT version only. Do not guess the publish step.

# 8. Health + counts
Write-Host "Checking the API (can take a few seconds)..."
$health = $null
for ($i = 0; $i -lt 30; $i++) {
    $health = curl.exe -s http://localhost:8000/health
    if ($health) { break }
    Start-Sleep -Seconds 2
}
if ($health) {
    Write-Host $health
} else {
    Write-Host "API did not answer on http://localhost:8000/health" -ForegroundColor Yellow
}
Write-Host "(status 'degraded' with engine_reachable false is expected until the openLCA engine runs.)"

Write-Host "Row counts of the main tables:"
docker compose exec -T postgres psql -U mobius -d mobius -c "select relname, n_live_tup from pg_stat_user_tables where relname in ('segment','powertrain','subcategory','category_powertrain','dataset_version','source','licence','parameter','process') order by relname;"

if (-not $NoWeb) { Write-Host "Website: http://localhost:5173" }
Write-Host "Done." -ForegroundColor Green
