# Demo runbook

Owner: Track 5 (Siddharth). Used for the offline dress rehearsals and the Grand Finale.
Last updated: 13 December 2026. Lines marked **[CONFIRM]** must be checked against the final release before the day.

The demo runs entirely from the laptop. It never downloads, builds or pulls anything, and it never changes the database. The offline laptop is the main demo; the hosted site is a bonus only if the hosted API is redeployed in time.

## What goes on the USB stick

Copy these together. None of them is in Git, and none contains a password.

- the whole `dist/` folder: `mobius-images.tar`, `mobius-images.tar.sha256`, `mobius-images.tar.manifest.json`, `image-manifest.txt`
- the approved offline database dump, kept out of Git, and a receipt with its SHA-256, migration baseline and exact published dataset label **[CONFIRM]**
- the backup video (3 minutes)

Never put a connection string, an API key or a `.env` file on the stick or in the repository.

Verify the label against the selected dump before copying it. This command reads
the archive locally and prints only published labels:

```bash
pg_restore --data-only --schema=mobius --table=dataset_version --file=- /path/to/mobius.dump |
  awk -F '\t' '/^COPY / { rows=1; next } $0=="\\." { rows=0 } rows && $3=="published" { print $2 }'
```

Compare that label and the SHA-256 with the handoff receipt. A draft in a working
snapshot does not establish the published demo version.

## Laptop requirements

- Docker Desktop installed and running (wait until it says "Engine running").
- WSL with an Ubuntu distro. Use it by name: `wsl -d Ubuntu ...`. A plain `wsl` may start the docker-desktop distro, which has no bash.
- The repository checked out at the frozen commit (recorded in `dist/image-manifest.txt`).

## Start the demo (Wi-Fi may be off)

From the repository folder in PowerShell:

```
wsl -d Ubuntu bash scripts/demo.sh
```

It is strict offline: no pull, no build, no download. It checks, in order:

1. tools and the Docker daemon
2. the image archive hash (`mobius-images.tar.sha256`)
3. the images are present locally (it loads them from `dist/mobius-images.tar` if they are missing)
4. each image ID matches `dist/image-manifest.txt`
5. the checkout matches the frozen commit
6. static inputs (`data/records`, `data/cache`) exist

Then it starts postgres, does a read-only check that the database is provisioned (it never restores, migrates, seeds or wipes), starts the API and the website, and waits up to 90 seconds for both to answer.

A healthy start ends with:

```
Ready. Open http://localhost:5173
Health: http://localhost:8000/health  (status 'degraded' is expected while production blockers remain)
```

Open http://localhost:5173.

## Stop and restart

- Stop: `docker compose stop` (keeps the containers and the database).
- Start again: run the start command above.
- **Never** run `docker compose down -v`, `clean-boot.ps1 -Wipe` or anything that deletes volumes at the venue. That deletes the database.

## If something fails

Every `[FAIL]` line says "Nothing was pulled, built or downloaded, and nothing was stopped or deleted", so it is safe to fix the cause and run the start command again. Wording may differ slightly from the table.

| Message starts with | Meaning | Action |
|---|---|---|
| Docker daemon / tools missing | Docker Desktop is not running, or the wrong WSL distro | Start Docker Desktop and wait for "Engine running". Use `wsl -d Ubuntu`. |
| Missing `dist/mobius-images.tar.sha256` | The freeze was not run, or `dist/` was copied incompletely | Copy the whole `dist/` folder from the USB stick again. |
| Archive hash mismatch | The tar file is damaged or incomplete | Copy `dist/` from the USB stick again. Do not edit the hash file. |
| Image ... does not match the frozen release (expected ... found ...) | The images on this laptop are not the frozen ones | Remove the three images, then run the start command. It reloads them from the archive: `docker rmi mobius-api mobius-web postgres:16-alpine` |
| Checkout does not match the frozen commit | Different code than was frozen | Check out the commit recorded in `dist/image-manifest.txt`. |
| Database not provisioned | The database volume is empty | Stop. Do not restore it yourself. Ask Udarsh for the approved offline database and procedure. |
| API or website did not answer within 90 s | A container failed to start | Read the log lines the script prints. Try `docker compose ps`, then run the start command again. |

If the laptop itself fails, play the backup video.

## Data modes

- **LIVE**: the website reads the local API and database. This is what the offline start gives. The header reads "Database live".
- **CACHED**: pre-verified result snapshots from `data/cache/`. Unavailable for this demo: Anas verified on `main` (`be83b09`, 12 Dec) that `data/cache/` holds only `README.md` and `.gitkeep`, so there are no approved snapshots. Describe CACHED as unavailable.
- **ILLUSTRATIVE**: clearly labelled synthetic data. It must never be presented as real results.

Check the mode banner on screen before saying anything about a number.

## Known blockers (say these plainly)

The health check lists two production blockers: no approved characterisation method, and no published vehicle with a valid pinned product system. While they stand, real calculation runs stay blocked. **[CONFIRM]** the final state with Udarsh and Track 2 before the day, because it decides whether the Simulation page can show vehicles.

## Demo script (about 3 minutes)

1. **What this is (30 s).** Database page: the published dataset version, the source count, and the status banner "real runs blocked (2)". State the blockers honestly.
2. **Source Inspector (60 s).** Click a number to open its source: title, publisher, locator, licence, document SHA-256 and permissions, and the link at the cited page. Then open a licence-withheld value: the inspector shows "Value withheld" and hides the locator, hash and history.
3. **Correction and version comparison (45 s).** Data review page, "Correction and version comparison - DEMO FIXTURE", tab "What changed". Say clearly that this is a labelled fixture modelled on real reviewed corrections. It changes nothing, and a published version never changes: a correction appears in the next version.
4. **Simulation (30 s), only if vehicles are available. [CONFIRM]** Pick two vehicles and show the source badges and the coverage check. If no vehicles are available, skip this step and say so.
5. **Limitations and disclosures (15 s).** See below.

## Disclosures

- Real runs are blocked until the two production blockers are cleared.
- The correction demo is fixture text, not live records.
- AI-assisted extraction: the extractor (`tools/extraction/extract.py`, merged in #113) uses Google Gemini (`gemini-3.5-flash`). Only the two public Gazette PDFs (ELV Rules 2025, Battery Waste Management Rules 2022) were sent to it, with approval from Udarsh. Its only scored run is a smoke benchmark of 9 items (6 table, 3 prose) on 12 Dec 2026, scored by `score.py`: Gemini 9/9 values, units and pages (boundary 8/9), the no-key rules baseline 2/9 values. The unedited `score.py` output is in `tools/extraction/benchmark/results/`. If quoted, say n = 9 with wide intervals, and that false acceptance and scanned pages were not evaluated and there is no OCR. Never quote a number that `score.py` has not produced from a real extractor run.
- Any AI-proposed value is a draft, always unverified, until a curator has read it in the primary source.

## Before the day (checklist)

- [ ] Release commit: Anas tags `main` at the last `api/` or `web/` merge (cut-off 15 Dec 12:00 IST) and posts the SHA. Freeze from that tag and record the SHA here: ____. **[CONFIRM after the tag]**
- [ ] On a good network: `powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -SaveImages`, then `powershell -ExecutionPolicy Bypass -File scripts\freeze-release.ps1`. Do not change `api/` or `web/` afterwards, or freeze again.
- [ ] `wsl -d Ubuntu bash scripts/demo.sh` ends with Ready and no `[warn] Tracked files differ`.
- [ ] Repeat with Wi-Fi off, after `docker compose down` and `docker rmi mobius-api mobius-web postgres:16-alpine` (never `-v`). The images must load from `dist/`.
- [ ] Open every page in the script once on the frozen build.
- [ ] `dist/`, the dump and the video are on the USB stick and on a second copy.
- [ ] V1-V18 on the frozen commit: the CI V1-V18 job is green on that exact commit SHA (record the SHA and the Actions run link here). Anas verified it on `cf658cf`; it must be checked again on the frozen commit. **[CONFIRM after the freeze]**
- [ ] No `.env`, connection string or key is in the repository, in `dist/` or on the stick.

## Re-freezing

Any merge that changes `api/` or `web/` makes the saved images stale. After the last merge: pull the release commit, make sure `git status` is clean, then run the two commands in the checklist above and repeat the offline check.
