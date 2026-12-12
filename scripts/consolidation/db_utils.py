"""Shared PostgreSQL, checkpoint, and fingerprinting utilities for MOBIUS consolidation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

REPO_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = REPO_ROOT / "api"
for _p in (str(REPO_ROOT), str(API_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.integrate_scientific_update import (
    CANONICAL_PROTECTED_DBS,
    PROTECTED_SYSTEM_DBS,
    compute_record_fingerprint,
    compute_schema_fingerprint,
)

__all__ = [
    "CANONICAL_PROTECTED_DBS",
    "PROTECTED_SYSTEM_DBS",
    "CheckpointStore",
    "LocalPgConfig",
    "RemotePgConfig",
    "compute_record_fingerprint",
    "compute_schema_fingerprint",
    "local_conn",
    "remote_conn",
    "remote_conninfo",
    "remote_env",
    "run_cmd",
    "sha256_file",
    "utc_now_iso",
    "validate_pg_ident",
]

_SAFE_PG_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$-]{0,62}$")


def validate_pg_ident(ident: str) -> str:
    """Validate a PostgreSQL database or role identifier before CLI/SQL interpolation."""
    if not _SAFE_PG_IDENT_RE.fullmatch(ident):
        raise ValueError(f"Unsafe PostgreSQL identifier: {ident!r}")
    return ident


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file without loading the whole file into memory."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class LocalPgConfig:
    """Connection settings for the local PostgreSQL Docker instance."""

    container: str = field(
        default_factory=lambda: os.environ.get(
            "MOBIUS_PG_CONTAINER", "mobius-codex-battery-20261206"
        )
    )
    host: str = field(
        default_factory=lambda: os.environ.get("MOBIUS_PG_HOST", "127.0.0.1")
    )
    port: int = field(
        default_factory=lambda: int(os.environ.get("MOBIUS_PG_PORT", "55441"))
    )
    user: str = field(
        default_factory=lambda: os.environ.get("MOBIUS_PG_USER", "mobius")
    )
    password: str = field(
        default_factory=lambda: os.environ.get("MOBIUS_PG_PASSWORD", "mobius")
    )

    def dsn(self, dbname: str) -> str:
        """Return libpq DSN for a database on the local PostgreSQL instance."""
        return (
            f"host={self.host} port={self.port} dbname={dbname} "
            f"user={self.user} password={self.password} connect_timeout=10"
        )


@dataclass(frozen=True)
class RemotePgConfig:
    """Connection settings for Supabase PostgreSQL using PGPASSFILE (no inline secrets)."""

    host: str = field(
        default_factory=lambda: os.environ.get(
            "MOBIUS_SUPABASE_HOST", "aws-1-ap-northeast-2.pooler.supabase.com"
        )
    )
    port: int = 5432
    dbname: str = "postgres"
    user: str = field(
        default_factory=lambda: os.environ.get(
            "MOBIUS_SUPABASE_USER", "postgres.<project-ref>"
        )
    )
    sslmode: str = "require"
    sslrootcert: str | None = None
    pgpass_file: Path = Path.home() / "mobius-private/credentials/supabase.pgpass"

    def project_ref(self) -> str | None:
        """Extract Supabase project reference from pooler username if present."""
        if "." in self.user:
            ref = self.user.split(".", 1)[1].strip()
            if ref and ref != "<project-ref>":
                return ref
        env_ref = os.environ.get("MOBIUS_SUPABASE_REF", "").strip()
        return env_ref or None

    def conninfo(self) -> str:
        """Return libpq conninfo string without password."""
        parts = [
            f"host={self.host}",
            f"port={self.port}",
            f"dbname={self.dbname}",
            f"user={self.user}",
            f"sslmode={self.sslmode}",
            "connect_timeout=30",
        ]
        if self.sslrootcert:
            parts.append(f"sslrootcert={self.sslrootcert}")
        return " ".join(parts)


def remote_conninfo(cfg: RemotePgConfig) -> str:
    """Return libpq conninfo string for remote Supabase."""
    return cfg.conninfo()


def remote_env(cfg: RemotePgConfig) -> dict[str, str]:
    """Return process environment with PGPASSFILE pointing to the pgpass path."""
    if not cfg.pgpass_file.is_file():
        raise FileNotFoundError(f"PGPASSFILE not found: {cfg.pgpass_file}")
    env = os.environ.copy()
    env["PGPASSFILE"] = str(cfg.pgpass_file)
    return env


@contextmanager
def local_conn(
    cfg: LocalPgConfig, dbname: str, *, autocommit: bool = False, readonly: bool = True
) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Open a psycopg connection to a local database."""
    with psycopg.connect(
        cfg.dsn(dbname), autocommit=autocommit, row_factory=dict_row
    ) as conn:
        if readonly and not autocommit:
            conn.read_only = True
        yield conn


def _is_definitive_auth_error(exc: BaseException) -> bool:
    """Return True if an authentication error must fail fast without retrying."""
    msg = str(exc).lower()
    if "eauthquery" in msg or "secret check timed out" in msg:
        return False
    return isinstance(exc, psycopg.errors.InvalidPassword) or (
        "password authentication failed" in msg
    )


def _connect_remote_with_retry(
    cfg: RemotePgConfig,
    *,
    autocommit: bool,
    max_attempts: int = 3,
    base_delay: float = 1.0,
) -> psycopg.Connection[dict[str, Any]]:
    last_exc: Exception | None = None
    attempts = max(1, max_attempts)
    for attempt in range(1, attempts + 1):
        try:
            return psycopg.connect(
                cfg.conninfo(),
                passfile=str(cfg.pgpass_file),
                autocommit=autocommit,
                row_factory=dict_row,
            )
        except psycopg.OperationalError as exc:
            if _is_definitive_auth_error(exc) or attempt >= attempts:
                raise
            last_exc = exc
            time.sleep(base_delay * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


@contextmanager
def remote_conn(
    cfg: RemotePgConfig,
    *,
    autocommit: bool = False,
    readonly: bool = True,
    max_attempts: int = 4,
    base_delay: float = 2.0,
) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Open a psycopg connection to Supabase using PGPASSFILE (never reads the secret)."""
    if not cfg.pgpass_file.is_file():
        raise FileNotFoundError(f"PGPASSFILE not found: {cfg.pgpass_file}")
    with _connect_remote_with_retry(
        cfg,
        autocommit=autocommit,
        max_attempts=max_attempts,
        base_delay=base_delay,
    ) as conn:
        if readonly and not autocommit:
            conn.read_only = True
        yield conn


def run_cmd(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    input_bytes: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Execute a subprocess safely without shell expansion."""
    return subprocess.run(
        cmd,
        env=env,
        cwd=str(cwd) if cwd else None,
        input=input_bytes,
        capture_output=True,
        check=check,
    )


class CheckpointStore:
    """Atomic JSON checkpoint store for resumable multi-stage consolidation."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"created_at": utc_now_iso(), "stages": {}}
        loaded = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise TypeError(f"Corrupt checkpoint file: {self.path}")
        loaded.setdefault("stages", {})
        return loaded

    def save(self) -> None:
        """Persist checkpoint atomically with restrictive permissions."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = utc_now_iso()
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def mark_stage(self, stage: str, status: str, details: dict[str, Any]) -> None:
        """Record stage completion metadata and save."""
        self.data["stages"][stage] = {
            "status": status,
            "completed_at": utc_now_iso(),
            "details": details,
        }
        self.save()

    def get_stage(self, stage: str) -> dict[str, Any] | None:
        """Return recorded stage entry if present."""
        stages = self.data.get("stages", {})
        entry = stages.get(stage)
        return entry if isinstance(entry, dict) else None
