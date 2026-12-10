# MOBIUS clean boot for Windows (no make / bash needed). Owner: Track 5 (hardened for Track 3 upgrade safety).
#
# Starts postgres, verifies/applies db/migrations in order, loads db/seeds,
# then starts api (+ web) and prints the API health and row counts.
#
# Usage (from the MOBIUS folder):
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1                                 # fresh start or tracked-schema start
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -ExistingMigrations 19          # upgrade existing DB at confirmed migration 0019
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe                           # delete the database volume first
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -NoWeb                          # skip the website container
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -LoadRecords                    # also load data/records as a DRAFT seed-v0.1
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe -RestoreDump C:\path\mobius.dump -DumpMigrations 19 -DumpSha256 <sha256>
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -SaveImages                     # ONLINE, once: build + save images + manifest to dist\
#   powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe -Offline -RestoreDump C:\path\mobius.dump -DumpMigrations 19 -DumpSha256 <sha256>
#
# -Wipe deletes the local database volume (docker compose down -v). Use it only
# when you want a fresh database; this script never wipes a database automatically.
#
# -ExistingMigrations <NNNN> confirms the highest migration already applied on an existing
# schema that lacks mobius.schema_migration history (mirroring `make migrate-after AFTER=NNNN`).
#
# -LoadRecords runs Track 1's loader (app.provenance.loader) inside a temporary api container.
# It only creates or refreshes a DRAFT dataset version and does NOT publish anything.
#
# -RestoreDump restores a pg_dump (custom format) into an EMPTY database (-Wipe),
# verifies its SHA-256 (when -DumpSha256 or a verified manifest is present), applies only
# migrations newer than the confirmed -DumpMigrations baseline (or verified backup manifest),
# runs idempotent seeds, and then starts api/web. Historical or research dumps often contain
# draft dataset versions rather than a published database and remain private outside Git.
#
# -SaveImages (ONLINE, re-run after any change to api/, web/, or HEAD): builds api and web,
# pulls postgres, saves all images into -ImageArchive (default dist\mobius-images.tar), and writes
# -ImageManifest (default dist\mobius-images.tar.manifest.json) with Git commit, archive SHA-256,
# and Docker image IDs. Neither archive nor manifest is committed (ignored under dist/).
#
# -Offline: never builds and never pulls. Validates -ImageManifest against the current checkout
# and Docker image IDs; if any required image is missing or outdated, verifies the archive SHA-256
# and loads -ImageArchive, re-verifies image IDs, and starts with --no-build --pull never.
#
# Assumes the default POSTGRES_USER / POSTGRES_DB (both "mobius") from .env.example.

param(
    [switch]$Wipe,
    [switch]$NoWeb,
    [switch]$LoadRecords,
    [string]$RestoreDump = "",
    [string]$DumpSha256 = "",
    [Nullable[int]]$DumpMigrations = $null,
    [string]$DumpManifest = "",
    [Nullable[int]]$ExistingMigrations = $null,
    [switch]$Offline,
    [switch]$SaveImages,
    [string]$ImageArchive = "dist\mobius-images.tar",
    [string]$ImageManifest = ""
)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Fail($message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

function Normalize-Sha256([string]$hex) {
    return $hex.Trim().ToLowerInvariant()
}

function Get-SupportedMigrations {
    $files = Get-ChildItem "db\migrations\*.sql" -ErrorAction SilentlyContinue | Sort-Object Name
    if (-not $files) { Fail "No migration files found under db\migrations\." }
    $list = @()
    foreach ($f in $files) {
        if ($f.Name -notmatch '^(\d{4})_.+\.sql$') {
            Fail "Unsupported migration filename format (expected NNNN_name.sql): $($f.Name)"
        }
        $list += [PSCustomObject]@{
            Number = [int]$matches[1]
            Name   = $f.Name
        }
    }
    return $list | Sort-Object Number
}

function Ensure-MigrationTrackingTable {
    $ddl = @"
CREATE TABLE IF NOT EXISTS mobius.schema_migration (
    version integer PRIMARY KEY,
    filename text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"@
    $ddl | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q
    if ($LASTEXITCODE -ne 0) { Fail "Failed to ensure mobius.schema_migration tracking table." }
}

function Record-MigrationApplied([int]$version, [string]$filename) {
    $safeName = $filename.Replace("'", "''")
    $sql = "INSERT INTO mobius.schema_migration (version, filename) VALUES ($version, '$safeName') ON CONFLICT (version) DO NOTHING;"
    $sql | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q
    if ($LASTEXITCODE -ne 0) { Fail "Failed to record applied migration $filename." }
}

function Apply-MigrationFile($mig) {
    Write-Host "  $($mig.Name)"
    docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/migrations/$($mig.Name)"
    if ($LASTEXITCODE -ne 0) { Fail "Migration failed: $($mig.Name). Database stopped before starting API." }
    Ensure-MigrationTrackingTable
    Record-MigrationApplied $mig.Number $mig.Name
}

$supportedMigrations = @(Get-SupportedMigrations)
$supportedNumbers = @($supportedMigrations | ForEach-Object { $_.Number })
$latestMigration = ($supportedNumbers | Measure-Object -Maximum).Maximum

if ($null -ne $ExistingMigrations -and ($supportedNumbers -notcontains [int]$ExistingMigrations)) {
    Fail "Unsupported -ExistingMigrations '$ExistingMigrations'. Valid migration numbers: $($supportedNumbers -join ', ')."
}

# 0. Check the restore options before touching anything
$dumpPath = ""
$resolvedDumpBaseline = $null
if ($RestoreDump) {
    if ($LoadRecords) { Fail "-RestoreDump and -LoadRecords cannot be combined." }
    if ($null -ne $ExistingMigrations) { Fail "-RestoreDump and -ExistingMigrations cannot be combined; use -DumpMigrations for backups." }
    if (-not (Test-Path $RestoreDump)) { Fail "Dump file not found: $RestoreDump" }
    $dumpPath = (Resolve-Path $RestoreDump).Path
    $actualDumpSha = Normalize-Sha256 (Get-FileHash $dumpPath -Algorithm SHA256).Hash
    Write-Host "Dump SHA-256: $actualDumpSha"

    if ($DumpSha256) {
        $expectedSha = Normalize-Sha256 $DumpSha256
        if ($actualDumpSha -ne $expectedSha) {
            Fail "Dump SHA-256 mismatch. Expected $expectedSha, got $actualDumpSha."
        }
        Write-Host "Dump SHA-256 matches -DumpSha256."
    }

    $candidateDumpManifest = if ($DumpManifest) { $DumpManifest } else { "$dumpPath.manifest.json" }
    if ($DumpManifest -and (-not (Test-Path $DumpManifest))) {
        Fail "Backup manifest not found: $DumpManifest"
    }
    if (Test-Path $candidateDumpManifest) {
        try {
            $m = Get-Content $candidateDumpManifest -Raw | ConvertFrom-Json
        } catch {
            Fail "Invalid JSON in backup manifest: $candidateDumpManifest"
        }
        if (-not $m.dump_sha256 -or $null -eq $m.highest_migration) {
            Fail "Backup manifest $candidateDumpManifest must specify dump_sha256 and highest_migration."
        }
        if ((Normalize-Sha256 ([string]$m.dump_sha256)) -ne $actualDumpSha) {
            Fail "Backup manifest SHA-256 does not match $dumpPath."
        }
        $manifestMig = [int]$m.highest_migration
        if ($supportedNumbers -notcontains $manifestMig) {
            Fail "Backup manifest specifies unsupported migration number: $manifestMig."
        }
        $resolvedDumpBaseline = $manifestMig
        Write-Host "Verified backup manifest $candidateDumpManifest (highest_migration=$resolvedDumpBaseline)."
    }

    if ($null -ne $DumpMigrations) {
        $explicitMig = [int]$DumpMigrations
        if ($supportedNumbers -notcontains $explicitMig) {
            Fail "Unsupported -DumpMigrations '$explicitMig'. Valid migration numbers: $($supportedNumbers -join ', ')."
        }
        if ($null -ne $resolvedDumpBaseline -and $resolvedDumpBaseline -ne $explicitMig) {
            Fail "Inconsistent backup baseline: -DumpMigrations is $explicitMig but manifest declares $resolvedDumpBaseline."
        }
        $resolvedDumpBaseline = $explicitMig
    }

    if ($null -eq $resolvedDumpBaseline) {
        Fail "RestoreDump requires an explicit -DumpMigrations <NNNN> baseline (for example -DumpMigrations 19) or a verified .manifest.json sidecar. Guessing migration 0008 is disabled."
    }
}

# 1. Docker must be running
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Fail "Docker is not running. Start Docker Desktop and wait until the engine is running."
}

$manifestPath = if ($ImageManifest) { $ImageManifest } else { "$ImageArchive.manifest.json" }

# 2b. Save the images + identity manifest for offline use, then stop (needs internet)
if ($SaveImages) {
    Write-Host "Building the api and web images and saving all images to $ImageArchive ..."
    docker compose build api web
    if ($LASTEXITCODE -ne 0) { Fail "docker compose build failed" }
    docker compose pull postgres
    if ($LASTEXITCODE -ne 0) { Fail "Could not pull the postgres image (internet is needed for -SaveImages)." }
    $images = @(docker compose config --images | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($images.Count -eq 0) { Fail "No images resolved from docker compose config --images." }

    $imageEntries = @()
    foreach ($img in $images) {
        $imgId = (docker image inspect --format "{{.Id}}" $img 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -ne 0 -or -not $imgId) { Fail "Could not inspect built image ID for $img." }
        $imageEntries += [ordered]@{ name = $img; id = $imgId }
    }

    $dir = Split-Path $ImageArchive
    if ($dir) { New-Item -ItemType Directory -Force $dir | Out-Null }
    $mdir = Split-Path $manifestPath
    if ($mdir) { New-Item -ItemType Directory -Force $mdir | Out-Null }

    docker save -o $ImageArchive @images
    if ($LASTEXITCODE -ne 0) { Fail "docker save failed" }
    $archiveSha = Normalize-Sha256 (Get-FileHash $ImageArchive -Algorithm SHA256).Hash

    $gitCommit = ""
    $gitDirty = $false
    if (Get-Command git -ErrorAction SilentlyContinue) {
        $gitCommit = (git rev-parse HEAD 2>$null | Out-String).Trim()
        $gitStatus = (git status --porcelain 2>$null | Out-String).Trim()
        $gitDirty = [bool]$gitStatus
    }
    $manifestObj = [ordered]@{
        schema_version = 1
        git_commit     = $gitCommit
        git_dirty      = $gitDirty
        image_archive  = (Split-Path $ImageArchive -Leaf)
        archive_sha256 = $archiveSha
        images         = $imageEntries
    }
    ($manifestObj | ConvertTo-Json -Depth 5) | Set-Content -Path $manifestPath -Encoding UTF8
    Write-Host "Saved: $($images -join ', ')"
    Write-Host "Archive: $((Resolve-Path $ImageArchive).Path) (sha256=$archiveSha)"
    Write-Host "Manifest: $((Resolve-Path $manifestPath).Path). Never commit dist\ artifacts."
    exit 0
}

# 2c. Offline: verify exact expected image identities & archive checksum before loading or starting
if ($Offline) {
    if (-not (Test-Path $manifestPath)) {
        Fail "Offline mode requires image identity manifest '$manifestPath'. Re-run -SaveImages online to generate the archive and manifest."
    }
    try {
        $imgManifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    } catch {
        Fail "Invalid JSON in offline image manifest '$manifestPath'."
    }
    if (-not $imgManifest.archive_sha256 -or -not $imgManifest.images) {
        Fail "Offline image manifest '$manifestPath' is incomplete (missing archive_sha256 or images)."
    }
    if ($imgManifest.git_commit -and (Test-Path ".git") -and (Get-Command git -ErrorAction SilentlyContinue)) {
        $headCommit = (git rev-parse HEAD 2>$null | Out-String).Trim()
        if ($headCommit -and $imgManifest.git_commit -ne $headCommit) {
            Fail "Offline image manifest commit ($($imgManifest.git_commit)) does not match checked-out HEAD ($headCommit). Refusing stale offline images; re-run -SaveImages."
        }
    }

    $images = @(docker compose config --images | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $expectedByName = @{}
    foreach ($entry in $imgManifest.images) {
        if ($entry.name -and $entry.id) { $expectedByName[[string]$entry.name] = [string]$entry.id }
    }
    $staleOrMissing = @()
    foreach ($img in $images) {
        if (-not $expectedByName.ContainsKey($img)) {
            Fail "Offline image manifest '$manifestPath' does not declare an expected identity for required image '$img'."
        }
        $actualId = (docker image inspect --format "{{.Id}}" $img 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -ne 0 -or $actualId -ne $expectedByName[$img]) {
            $staleOrMissing += "$img (local='$actualId', expected='$($expectedByName[$img])')"
        }
    }

    if ($staleOrMissing.Count -gt 0) {
        Write-Host "Local images missing or outdated vs manifest:"
        foreach ($item in $staleOrMissing) { Write-Host "  - $item" }
        if (-not (Test-Path $ImageArchive)) {
            Fail "Offline mode needs image archive '$ImageArchive'. Copy both archive and manifest from -SaveImages."
        }
        $actualArchiveSha = Normalize-Sha256 (Get-FileHash $ImageArchive -Algorithm SHA256).Hash
        $expectedArchiveSha = Normalize-Sha256 ([string]$imgManifest.archive_sha256)
        if ($actualArchiveSha -ne $expectedArchiveSha) {
            Fail "Image archive SHA-256 mismatch. Expected $expectedArchiveSha, got $actualArchiveSha."
        }
        Write-Host "Archive SHA-256 verified ($actualArchiveSha). Loading images from $ImageArchive ..."
        docker load -i $ImageArchive
        if ($LASTEXITCODE -ne 0) { Fail "docker load failed" }

        foreach ($img in $images) {
            $reloadedId = (docker image inspect --format "{{.Id}}" $img 2>$null | Out-String).Trim()
            if ($LASTEXITCODE -ne 0 -or $reloadedId -ne $expectedByName[$img]) {
                Fail "Image '$img' still does not match expected identity after loading '$ImageArchive' (got '$reloadedId', expected '$($expectedByName[$img])')."
            }
        }
        Write-Host "All loaded image identities verified."
    } else {
        Write-Host "All local Docker images match the verified offline manifest."
    }
}

# 2d. Ensure .env before touching compose stack
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

# 3. Optional explicit wipe
if ($Wipe) {
    Write-Host "Wiping containers and the database volume..."
    docker compose down -v
    if ($LASTEXITCODE -ne 0) { Fail "docker compose down -v failed" }
}

# 4. Start postgres FIRST so api/worker never runs against an unmigrated or partially migrated DB
Write-Host "Starting postgres..."
if ($Offline) {
    docker compose up -d --no-build --pull never postgres
} else {
    docker compose up -d postgres
}
if ($LASTEXITCODE -ne 0) { Fail "docker compose up postgres failed" }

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

# 6. Database restore, confirmed incremental upgrade, or fresh migration (stops immediately on failure)
$present = (docker compose exec -T postgres psql -U mobius -d mobius -tAc "select to_regclass('mobius.dataset_version') is not null" | Out-String).Trim()
if ($RestoreDump) {
    if ($present -eq "t") {
        Fail "The database already has the mobius schema. Never auto-wiping; rerun with -Wipe -RestoreDump <file>."
    }
    Write-Host "Restoring dump into empty database (confirmed baseline migration $resolvedDumpBaseline)..."
    docker compose exec -T postgres rm -f /tmp/restore.dump
    docker compose cp "$dumpPath" postgres:/tmp/restore.dump
    if ($LASTEXITCODE -ne 0) { Fail "Could not copy the dump into the postgres container" }
    docker compose exec -T postgres pg_restore -U mobius --no-owner --exit-on-error -d mobius /tmp/restore.dump
    if ($LASTEXITCODE -ne 0) { Fail "pg_restore reported errors" }
    docker compose exec -T postgres rm -f /tmp/restore.dump

    Ensure-MigrationTrackingTable
    foreach ($mig in ($supportedMigrations | Where-Object { $_.Number -le $resolvedDumpBaseline })) {
        Record-MigrationApplied $mig.Number $mig.Name
    }
    $pending = @($supportedMigrations | Where-Object { $_.Number -gt $resolvedDumpBaseline })
    if ($pending.Count -gt 0) {
        Write-Host "Applying migrations newer than baseline $resolvedDumpBaseline ..."
        foreach ($mig in $pending) { Apply-MigrationFile $mig }
    } else {
        Write-Host "Restored backup is already at latest migration ($latestMigration)."
    }
} elseif ($present -eq "t") {
    $hasTracker = (docker compose exec -T postgres psql -U mobius -d mobius -tAc "select to_regclass('mobius.schema_migration') is not null" | Out-String).Trim()
    $trackedMaxRaw = ""
    if ($hasTracker -eq "t") {
        $trackedMaxRaw = (docker compose exec -T postgres psql -U mobius -d mobius -tAc "select coalesce(max(version)::text, '') from mobius.schema_migration" | Out-String).Trim()
    }
    $confirmedCurrent = $null
    if ($trackedMaxRaw) {
        $confirmedCurrent = [int]$trackedMaxRaw
        if ($null -ne $ExistingMigrations -and [int]$ExistingMigrations -ne $confirmedCurrent) {
            Fail "Confirmed tracker baseline ($confirmedCurrent) disagrees with -ExistingMigrations ($ExistingMigrations). Refusing to proceed."
        }
        Write-Host "Confirmed existing schema migration baseline from mobius.schema_migration: $confirmedCurrent"
    } elseif ($null -ne $ExistingMigrations) {
        $confirmedCurrent = [int]$ExistingMigrations
        Write-Host "Using operator-confirmed existing schema migration baseline: $confirmedCurrent"
        Ensure-MigrationTrackingTable
        foreach ($mig in ($supportedMigrations | Where-Object { $_.Number -le $confirmedCurrent })) {
            Record-MigrationApplied $mig.Number $mig.Name
        }
    } else {
        Fail "Existing mobius schema detected without mobius.schema_migration history. Refusing to skip migrations or guess version. Confirm the database's highest applied migration and re-run with -ExistingMigrations <NNNN> (for example -ExistingMigrations 19), or inspect 'make migrate-after AFTER=<NNNN>'. Never wipe canonical data unintentionally."
    }

    if ($confirmedCurrent -gt $latestMigration) {
        Fail "Database migration ($confirmedCurrent) is newer than repository migration ($latestMigration)."
    } elseif ($confirmedCurrent -eq $latestMigration) {
        Write-Host "Existing database is already at latest migration ($latestMigration); skipping replay."
    } else {
        $pending = @($supportedMigrations | Where-Object { $_.Number -gt $confirmedCurrent })
        Write-Host "Upgrading existing database from migration $confirmedCurrent to $latestMigration ..."
        foreach ($mig in $pending) { Apply-MigrationFile $mig }
    }
} else {
    Write-Host "Applying all migrations to fresh database..."
    foreach ($mig in $supportedMigrations) { Apply-MigrationFile $mig }
}

# 7. Seeds (idempotent)
Write-Host "Loading seeds..."
foreach ($f in (Get-ChildItem "db\seeds\*.sql" | Sort-Object Name)) {
    Write-Host "  $($f.Name)"
    docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -q -f "/db/seeds/$($f.Name)"
    if ($LASTEXITCODE -ne 0) { Fail "Seed failed: $($f.Name)" }
}

# 8. Start api (+ web) only AFTER migrations and seeds succeed
$appServices = @("api")
if (-not $NoWeb) { $appServices += "web" }
Write-Host "Starting application services ($($appServices -join ', '))..."
if ($Offline) {
    Write-Host "Offline mode: no build, no pull."
    docker compose up -d --no-build --pull never @appServices
} else {
    docker compose up -d --build @appServices
}
if ($LASTEXITCODE -ne 0) { Fail "docker compose up $($appServices -join ' ') failed" }

# 8b. Optional: load data/records as a DRAFT dataset version (never publishes).
if ($LoadRecords) {
    Write-Host "Loading records into draft seed-v0.1 ..."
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

# 9. Health + counts
Write-Host "Checking the API (can take a few seconds)..."
$health = $null
for ($i = 0; $i -lt 30; $i++) {
    $health = curl.exe -s http://localhost:8000/health
    if ($health) { break }
    Start-Sleep -Seconds 2
}
if ($health) {
    Write-Host $health
    try {
        $hObj = $health | ConvertFrom-Json
        if ($hObj.database -ne $true) {
            Fail "API /health reported database=false after startup."
        }
    } catch {
        Fail "API /health did not return valid JSON: $health"
    }
} else {
    Fail "API did not answer on http://localhost:8000/health"
}
Write-Host "(status 'degraded' with engine_reachable false is expected until the openLCA engine runs or NumPy research mode is explicitly configured.)"

Write-Host "Row counts of the main tables:"
docker compose exec -T postgres psql -U mobius -d mobius -c "select relname, n_live_tup from pg_stat_user_tables where relname in ('segment','powertrain','subcategory','category_powertrain','dataset_version','source','licence','parameter','process') order by relname;"

if ($RestoreDump) {
    Write-Host "Dataset versions in the restored database:"
    docker compose exec -T postgres psql -U mobius -d mobius -c "select label, status, published_at from mobius.dataset_version order by created_at;"
}

if (-not $NoWeb) { Write-Host "Website: http://localhost:5173" }
Write-Host "Done." -ForegroundColor Green
