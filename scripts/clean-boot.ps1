# MOBIUS clean boot for Windows (no make / bash needed). Owner: Track 5.
#
# Starts postgres + api (+ web), applies db/migrations in order, loads db/seeds,
# then prints the API health and row counts.
#
# Usage (from the MOBIUS folder):
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1            # normal start
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe      # delete the database volume first
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -NoWeb     # skip the website container
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -LoadRecords   # also load data/records as a DRAFT seed-v0.1
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe -RestoreDump C:\full\path\mobius-seed-v0.1.dump
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -SaveImages   # ONLINE, once: build + save images to dist\mobius-images.tar
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe -Offline -RestoreDump C:\full\path\mobius-seed-v0.1.dump   # no internet needed
#
# -Wipe deletes the local database volume (docker compose down -v). Use it only
# when you want a fresh database.
#
# -LoadRecords runs Track 1's loader (app.provenance.loader) inside the api container. It only
# creates or refreshes a DRAFT dataset version. It does NOT publish anything: the publish step
# belongs to Track 1 and is deliberately not automated here.
#
# -RestoreDump restores Track 1's pg_dump (custom format) into an EMPTY database instead of running
# the migrations, then applies only the migrations newer than the dump (see -DumpMigrations), restarts
# the api, and runs the idempotent seeds (so seed files newer than the dump are applied). Use it with -Wipe. It cannot be combined with -LoadRecords (the dump
# already holds a published seed-v0.1, and published versions are never changed).
#   -DumpSha256      optional: expected SHA-256 of the dump; the script refuses a different file.
#   -DumpMigrations  highest migration number already inside the dump (default 8 = 0008).
# The dump is private to the team: keep it OUTSIDE the repository and never commit it.
#
# -SaveImages (run it ONLINE, and again after any change to api/ or web/): builds the api and web images,
# pulls postgres, and saves all images into -ImageArchive (default dist\mobius-images.tar). The archive is
# ignored by Git (dist/). Copy it to the demo laptop together with the dump. Then exits.
#
# -Offline: never builds and never pulls. If an image is missing locally it is loaded from -ImageArchive,
# then the stack starts with --no-build. Migrations and seeds come from the db\ folder, so they need no internet.
#
# Assumes the default POSTGRES_USER / POSTGRES_DB (both "mobius") from .env.example.

param(
    [switch]$Wipe,
    [switch]$NoWeb,
    [switch]$LoadRecords,
    [string]$RestoreDump = "",
    [string]$DumpSha256 = "",
    [int]$DumpMigrations = 8,
    [switch]$Offline,
    [switch]$SaveImages,
    [string]$ImageArchive = "dist\mobius-images.tar"
)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Fail($message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

# 0. Check the restore options before touching anything
$dumpPath = ""
if ($RestoreDump) {
    if ($LoadRecords) { Fail "-RestoreDump and -LoadRecords cannot be combined (the dump already has a published seed-v0.1)." }
    if (-not (Test-Path $RestoreDump)) { Fail "Dump file not found: $RestoreDump" }
    $dumpPath = (Resolve-Path $RestoreDump).Path
    if ($DumpSha256) {
        $actual = (Get-FileHash $dumpPath -Algorithm SHA256).Hash
        if ($actual -ne $DumpSha256) { Fail "Dump SHA-256 does not match. Expected $DumpSha256 but the file is $actual" }
        Write-Host "Dump SHA-256 matches."
    }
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

# 2b. Save the images for offline use, then stop (needs internet)
if ($SaveImages) {
    Write-Host "Building the api and web images and saving all images to $ImageArchive ..."
    docker compose build api web
    if ($LASTEXITCODE -ne 0) { Fail "docker compose build failed" }
    docker compose pull postgres
    if ($LASTEXITCODE -ne 0) { Fail "Could not pull the postgres image (internet is needed for -SaveImages)." }
    $images = @(docker compose config --images)
    $dir = Split-Path $ImageArchive
    if ($dir) { New-Item -ItemType Directory -Force $dir | Out-Null }
    docker save -o $ImageArchive @images
    if ($LASTEXITCODE -ne 0) { Fail "docker save failed" }
    Write-Host "Saved: $($images -join ', ')"
    Write-Host "File: $((Resolve-Path $ImageArchive).Path) ($((Get-Item $ImageArchive).Length) bytes). Never commit it."
    exit 0
}

# 2c. Offline: make sure every image is available locally (load the archive if not)
if ($Offline) {
    $images = @(docker compose config --images)
    $missing = @()
    foreach ($img in $images) {
        docker image inspect $img *> $null
        if ($LASTEXITCODE -ne 0) { $missing += $img }
    }
    if ($missing.Count -gt 0) {
        Write-Host "Images missing locally: $($missing -join ', ')"
        if (-not (Test-Path $ImageArchive)) {
            Fail "Offline mode needs the image archive: $ImageArchive was not found. Run -SaveImages once while online."
        }
        Write-Host "Loading images from $ImageArchive ..."
        docker load -i $ImageArchive
        if ($LASTEXITCODE -ne 0) { Fail "docker load failed" }
        foreach ($img in $missing) {
            docker image inspect $img *> $null
            if ($LASTEXITCODE -ne 0) { Fail "Image still missing after docker load: $img. Re-create the archive with -SaveImages." }
        }
    } else {
        Write-Host "All images are already present locally."
    }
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
if ($Offline) {
    Write-Host "Offline mode: no build, no pull."
    docker compose up -d --no-build --pull never @services
} else {
    docker compose up -d --build @services
}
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

# 6. Migrations (skipped if the schema is already there), or restore of Track 1's dump
$present = docker compose exec -T postgres psql -U mobius -d mobius -tAc "select to_regclass('mobius.dataset_version') is not null"
if ($RestoreDump) {
    if ("$present".Trim() -eq "t") {
        Fail "The database already has the mobius schema. A restore needs an empty database: rerun with -Wipe -RestoreDump <file>."
    }
    Write-Host "Restoring the dump (published seed-v0.1 and the drafts it contains)..."
    docker compose exec -T postgres rm -f /tmp/restore.dump
    docker compose cp "$dumpPath" postgres:/tmp/restore.dump
    if ($LASTEXITCODE -ne 0) { Fail "Could not copy the dump into the postgres container" }
    docker compose exec -T postgres pg_restore -U mobius --no-owner -d mobius /tmp/restore.dump
    if ($LASTEXITCODE -ne 0) { Fail "pg_restore reported errors" }
    docker compose exec -T postgres rm -f /tmp/restore.dump

    Write-Host "Applying migrations newer than the dump (after migration number $DumpMigrations)..."
    foreach ($f in (Get-ChildItem "db\migrations\*.sql" | Sort-Object Name | Where-Object { [int]($_.Name.Substring(0,4)) -gt $DumpMigrations })) {
        Write-Host "  $($f.Name)"
        docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/migrations/$($f.Name)"
        if ($LASTEXITCODE -ne 0) { Fail "Migration failed: $($f.Name)" }
    }
    docker compose restart api
} elseif ("$present".Trim() -eq "t") {
    Write-Host "Schema already present: skipping migrations (use -Wipe for a clean rebuild)."
} else {
    Write-Host "Applying migrations..."
    foreach ($f in (Get-ChildItem "db\migrations\*.sql" | Sort-Object Name)) {
        Write-Host "  $($f.Name)"
        docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/migrations/$($f.Name)"
        if ($LASTEXITCODE -ne 0) { Fail "Migration failed: $($f.Name)" }
    }
}

# 7. Seeds (idempotent). Also run after a restore, so seed files newer than the dump
#    (for example db/seeds/0002_production_profiles.sql) are applied.
Write-Host "Loading seeds..."
foreach ($f in (Get-ChildItem "db\seeds\*.sql" | Sort-Object Name)) {
    Write-Host "  $($f.Name)"
    docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/seeds/$($f.Name)"
    if ($LASTEXITCODE -ne 0) { Fail "Seed failed: $($f.Name)" }
}

# 7b. Optional: load data/records as a DRAFT dataset version (never publishes).
if ($LoadRecords) {
    Write-Host "Loading records into draft seed-v0.1 ..."
    # Remove any old copy first, otherwise docker cp would nest the folder inside it.
    docker compose exec -T api rm -rf /tmp/records
    docker compose cp data/records api:/tmp/records
    if ($LASTEXITCODE -ne 0) { Fail "Could not copy data/records into the api container" }

    $tmp = Join-Path $env:TEMP "mobius-loader.txt"
    cmd /c "docker compose exec -T api /app/.venv/bin/python -m app.provenance.loader --version seed-v0.1 --records /tmp/records --database-url postgresql://mobius:mobius@postgres:5432/mobius > ""$tmp"" 2>&1"
    $finished = Select-String -Path $tmp -Pattern "boundary_violations\(" -Quiet
    Select-String -Path $tmp -Pattern "publish_blockers\(|boundary_violations\(|Traceback|Error" | ForEach-Object { Write-Host "  $($_.Line)" }
    if (-not $finished) {
        Fail "The loader did not finish. Full output: $tmp"
    }
    Remove-Item $tmp
    Write-Host "Loaded as a DRAFT. publish_blockers above are to-dos for Track 1; nothing was published."
}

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

if ($RestoreDump) {
    Write-Host "Dataset versions in the database:"
    docker compose exec -T postgres psql -U mobius -d mobius -c "select label, status, published_at from mobius.dataset_version order by created_at;"
}

if (-not $NoWeb) { Write-Host "Website: http://localhost:5173" }
Write-Host "Done." -ForegroundColor Green
