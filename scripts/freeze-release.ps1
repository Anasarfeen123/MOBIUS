# Records the freeze for strict offline start (scripts/demo.sh).
#
# Run it right after `scripts\clean-boot.ps1 -SaveImages`, from the frozen commit,
# with NO image rebuild in between (a rebuild would make the archive and the
# local images differ). It writes two files next to the archive:
#   dist\mobius-images.tar.sha256   SHA-256 of the archive
#   dist\image-manifest.txt         git commit + the id of each image
#
#   powershell -ExecutionPolicy Bypass -File scripts\freeze-release.ps1
param([string]$Dist = "dist")

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$archive = Join-Path $Dist "mobius-images.tar"
if (-not (Test-Path $archive)) {
    throw "Missing $archive. Run scripts\clean-boot.ps1 -SaveImages first (online)."
}
$distFull = (Resolve-Path $Dist).Path

if (git status --porcelain --untracked-files=no) {
    Write-Warning "Tracked files have uncommitted changes. The manifest still records HEAD."
}

# LF line endings, two spaces between hash and name: the format `sha256sum -c` expects.
$hash = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLower()
[System.IO.File]::WriteAllText((Join-Path $distFull "mobius-images.tar.sha256"), "$hash  mobius-images.tar`n")

$lines = @("commit=$(git rev-parse HEAD)")
foreach ($image in "mobius-api:latest", "mobius-web:latest", "postgres:16-alpine") {
    $id = docker image inspect $image --format "{{.Id}}"
    if ($LASTEXITCODE -ne 0 -or -not $id) { throw "Image $image is not present locally." }
    $lines += "$image=$id"
}
[System.IO.File]::WriteAllText((Join-Path $distFull "image-manifest.txt"), ($lines -join "`n") + "`n")

Write-Host "Archive SHA-256: $hash"
Write-Host "Commit:          $(git rev-parse --short HEAD)"
Write-Host "Wrote $distFull\mobius-images.tar.sha256 and $distFull\image-manifest.txt"
Write-Host "Copy the whole dist folder to the USB stick. Never commit it."
