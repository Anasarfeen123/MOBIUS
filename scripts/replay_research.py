#!/usr/bin/env python3
"""Replay the reviewed Track 1/3 private packages without a coding agent.

Only previously reviewed, byte-pinned archives are executable. No automatic
migration, reset, publication, licence approval, or source-data Git commit.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
ARCHIVES = {
    "MOBIUS_ALL_VEHICLE_RESEARCH": "c82c7a3c52ab5f86e22dd1bc69a8d2960638a99775322673e8154694a37cd3aa",
    "MOBIUS_RESEARCH_DELTA_02": "8f90a83dd22ec22a2fe9c8d1c57229bb9566e437758cb20c57a4b6f33011e540",
    "MOBIUS_TRACK13_INDEPENDENT": "d43cc378df4c6082f6dd23adccd166526e2d95b564273ec4771d8b6fb08e1e30",
    "MOBIUS_PUBLIC_INTEGRATION": "83e554ea7f3b81654b5cf92b117d34a44d21865e50298e092f79e6c34fdb0604",
    "MOBIUS_216_MAIN_CATALOG": "0c05d2ff75f86c152b6628745680ea55b7ef8737413b918291287d8f2286bc09",
    "MOBIUS_253_NUMERIC_INTEGRATION": "c74ea666fbcaf6df52e167f1d68899dbfd8776f150b6d7af37852e45cee416ea",
    "MOBIUS_BLOCKER_RESOLUTION_225": "888532e752572ad3d5682cade43afdb76dc23f00c06f656bf572a8ad3202caca",
    "MOBIUS_FINAL_38": "3c74d6b52b0c5094336738068e406ea399a54f702769a4a6b48e299cb1bafa8b",
}
INTEGRATION = tuple(ARCHIVES)[:6]
QUALIFICATION = tuple(ARCHIVES)[6:]
PHASES = {
    "integration": INTEGRATION,
    "qualification": QUALIFICATION,
    "final": QUALIFICATION[-1:],
    "all": tuple(ARCHIVES),
}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_archive(path: Path, expected: str) -> None:
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or altered pinned archive: {path.name}")


def extract_archive(path: Path, destination: Path, name: str) -> Path:
    """Reject unexpected roots, traversal, symlinks and duplicate paths."""
    seen: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            p = PurePosixPath(entry.filename)
            if (
                p.is_absolute()
                or not p.parts
                or p.parts[0] != name
                or ".." in p.parts
                or "\\" in entry.filename
                or stat.S_ISLNK(entry.external_attr >> 16)
                or str(p) in seen
            ):
                raise ValueError(f"Unsafe archive member: {entry.filename}")
            seen.add(str(p))
        if archive.testzip() is not None:
            raise ValueError(f"Corrupt archive: {path.name}")
        archive.extractall(destination)
    return destination / name


def outside_repo(path: Path) -> Path:
    result = path.expanduser().resolve()
    if result == REPO or result.is_relative_to(REPO):
        raise ValueError("Keep private archives and output outside the repository")
    return result


def run(args: argparse.Namespace) -> None:
    archives = outside_repo(args.archive_dir)
    out = outside_repo(args.output_dir)
    selected = PHASES[args.phase]
    for name in selected:
        check_archive(archives / (name + ".zip"), ARCHIVES[name])
    print("Pinned archives checked:", ", ".join(selected), flush=True)
    if not args.apply:
        print("Preflight only: no database or filesystem changes.", flush=True)
        return

    url = os.environ.get("MOBIUS_DATABASE_URL", "")
    if not url or not args.confirm_disposable_db:
        raise ValueError(
            "Explicit MOBIUS_DATABASE_URL and disposable-DB confirmation required"
        )
    if args.phase in ("integration", "all") and not (
        args.noncommercial_only and args.accept_source_checks
    ):
        raise ValueError(
            "Integration requires explicit NC and source-check attestations"
        )

    # All writes are delegated to the existing guarded package scripts.
    # Refuse an un-migrated target rather than guessing or applying a migration.
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.connect() as db:
            v = db.execute(
                text(
                    "SELECT status, is_synthetic, research_reference_only "
                    "FROM mobius.dataset_version WHERE label=:label"
                ),
                {"label": args.version},
            ).one()
            if tuple(v) != ("draft", False, False):
                raise ValueError("Target must be the existing real scientific draft")
    finally:
        engine.dispose()

    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(REPO / "api"), env.get("PYTHONPATH", "")])
    roots = [outside_repo(root) for root in args.source_root]
    args.source_register = [outside_repo(path) for path in args.source_register]
    if args.check_icct_references and (
        args.phase not in ("qualification", "final", "all")
        or not args.accept_source_checks
    ):
        raise ValueError(
            "ICCT reference check requires qualification phase and source-check acceptance"
        )
    with tempfile.TemporaryDirectory(prefix="mobius-replay-", dir=out) as folder:
        temp = Path(folder)
        packages = {
            name: extract_archive(archives / (name + ".zip"), temp, name)
            for name in selected
        }

        def call(path: Path, *flags: str) -> None:
            print("Executing:", path.name, flush=True)
            subprocess.run(
                [sys.executable, str(path), *flags],
                cwd=REPO,
                env=env,
                check=True,
            )

        def root(name: str) -> Path:
            return packages["MOBIUS_" + name]

        confirm = ("--confirm-disposable-db",)
        target = ("--scientific-version", args.version)
        review = ("--repo", str(REPO), "--version", args.version, *confirm)
        extras = tuple(x for p in roots for x in ("--extra-source-root", str(p)))

        if args.phase in ("integration", "all"):
            # The 37 older reference rows depend on these exact source registers.
            prior = root("TRACK13_INDEPENDENT") / "private"
            nested = prior / "MOBIUS_Track13_Tyre_Freight_PRIVATE.zip"
            register = temp / "tyre_freight_source_register.csv"
            with zipfile.ZipFile(nested) as archive:
                register.write_bytes(archive.read("04_source_register.csv"))
            registers = (
                register,
                prior / "prior_source_review.csv",
                prior / "new_source_screening.csv",
                *args.source_register,
            )
            source_flags = tuple(
                flag
                for path in registers
                for flag in ("--source-register", str(path.resolve(strict=True)))
            )
            call(
                REPO / "scripts/import_private_research_evidence.py",
                "--database-url",
                url,
                "--all-root",
                str(root("ALL_VEHICLE_RESEARCH")),
                "--delta-root",
                str(root("RESEARCH_DELTA_02")),
                "--reference-sqlite",
                str(root("TRACK13_INDEPENDENT") / "private/private_reference.sqlite"),
                "--report-out",
                str(out / "private_disposition.csv"),
                *target,
                *source_flags,
            )
            call(
                root("PUBLIC_INTEGRATION") / "promote_verified.py",
                "--apply",
                *target,
                "--repo",
                str(REPO),
                *confirm,
                "--noncommercial-only",
                "--accept-source-checks",
                "--report-out",
                str(out / "public_integration.csv"),
            )
            call(
                root("216_MAIN_CATALOG") / "integrate_216.py",
                "--apply",
                *target,
                *confirm,
                "--accept-source-checks",
            )
            call(
                root("253_NUMERIC_INTEGRATION") / "integrate_253.py",
                "--apply",
                *target,
                "--repo",
                str(REPO),
                *confirm,
                "--internal-reference-only",
                "--itf-pdf",
                str(
                    root("PUBLIC_INTEGRATION")
                    / "private_sources"
                    / "life-cycle-assessment-passenger-transport-india.pdf"
                ),
                "--report-dir",
                str(out / "numeric253"),
            )
            call(
                root("253_NUMERIC_INTEGRATION") / "resolve_exact_blockers.py",
                "--apply",
                *target,
                "--repo",
                str(REPO),
                *confirm,
                "--report-dir",
                str(out / "exact-blockers"),
            )

        if args.phase in ("qualification", "all"):
            for script, report in (
                ("qualify_existing_draft.py", "verification225"),
                ("sync_source_scoped_rights.py", "rights225"),
            ):
                extra = extras if script.startswith("sync") else ()
                call(
                    root("BLOCKER_RESOLUTION_225") / script,
                    *review,
                    *extra,
                    "--report-dir",
                    str(out / report),
                    "--apply",
                )

        if args.phase in ("qualification", "final", "all"):
            for script, report in (
                ("qualify_remaining.py", "verification-final"),
                ("repair_rights.py", "rights-final"),
            ):
                call(
                    root("FINAL_38") / script,
                    *review,
                    *extras,
                    "--report-dir",
                    str(out / report),
                    "--apply",
                )

        if args.check_icct_references:
            call(
                REPO / "scripts/qualify_icct_references.py",
                "--pdf",
                str(
                    root("FINAL_38")
                    / "sources_PRIVATE"
                    / "Global-LCA-passenger-cars-jul2021_0.pdf"
                ),
                "--confirm-disposable-db",
                "--accept-source-checks",
                "--apply",
            )

    print("Replay finished; read the actual private reports. No publication attempted.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--phase", choices=PHASES, default="all")
    p.add_argument("--version", default="track13-scientific-20261207")
    p.add_argument("--source-root", type=Path, action="append", default=[])
    p.add_argument("--source-register", type=Path, action="append", default=[])
    p.add_argument("--check-icct-references", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--noncommercial-only", action="store_true")
    p.add_argument("--accept-source-checks", action="store_true")
    run(p.parse_args())


if __name__ == "__main__":
    main()
