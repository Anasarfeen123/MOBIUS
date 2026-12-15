"""Exercise rollback rejections on an explicitly named, isolated restored database."""

import os
import re
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.errors import LockNotAvailable, RaiseException

RELEASE = "canon-2026-v1"
CONFIRMATION = "traffic-withdrawn-queue-drained"
BODY = (
    Path(__file__).resolve().parent.parent / "first_activation_rollback_body.sql"
).read_text()


def configure(db: psycopg.Connection, key: str, digest: str, confirmation: str) -> None:
    db.execute(
        """
        SELECT set_config('mobius.first_rollback_release_key', %s, true),
               set_config('mobius.first_rollback_approved_sha256', %s, true),
               set_config('mobius.first_rollback_reason', 'disposable guard rehearsal', true),
               set_config('mobius.first_rollback_confirmation', %s, true)
        """,
        (key, digest, confirmation),
    )


def reject(
    db: psycopg.Connection,
    label: str,
    pattern: str,
    *,
    setup: str = "",
    key: str = RELEASE,
    digest: str,
    confirmation: str = CONFIRMATION,
) -> None:
    try:
        with db.transaction():
            configure(db, key, digest, confirmation)
            if setup:
                db.execute(setup)
            db.execute(BODY)
    except RaiseException as error:
        if pattern not in str(error):
            raise
        print(f"PASS {label}", flush=True)
    else:
        raise AssertionError(f"{label} unexpectedly succeeded")


def rehearse(dsn: str) -> None:
    with psycopg.connect(dsn) as db:
        row = db.execute(
            """
            SELECT id, mobius.canonical_release_content_sha256(id)
            FROM mobius.canonical_release
            WHERE release_key = %s AND release_role = 'candidate' AND NOT is_active
              AND approved_at IS NULL AND activated_at IS NULL
            """,
            (RELEASE,),
        ).fetchone()
        assert row is not None, "Expected the unapproved candidate baseline"
        target_id, digest = row
        try:
            db.execute(
                "ALTER TABLE mobius.canonical_release DROP CONSTRAINT canonical_live_staging_hold"
            )
            db.execute(
                """
                UPDATE mobius.canonical_release
                SET release_role = 'active', is_active = true,
                    approved_at = now(), approved_by = 'disposable guard rehearsal',
                    approved_content_sha256 = %s, activated_at = now(),
                    activated_by = 'disposable guard rehearsal'
                WHERE id = %s
                """,
                (digest, target_id),
            )
            reject(
                db,
                "wrong fingerprint",
                "expected approved active release",
                digest="0" * 64,
            )
            reject(
                db,
                "unknown release",
                "expected approved active release",
                key="missing",
                digest=digest,
            )
            reject(
                db,
                "missing confirmation",
                "traffic/queue confirmation required",
                confirmation="",
                digest=digest,
            )
            reject(
                db,
                "unauthorized role",
                "registry owner privileges",
                setup="SET LOCAL ROLE mobius_canonical_preview",
                digest=digest,
            )
            reject(
                db,
                "another approved release",
                "another release has approval or activation history",
                setup="""
                    INSERT INTO mobius.canonical_release
                        (id, release_key, label, release_role, dataset_version_id, approved_at)
                    SELECT gen_random_uuid(), 'other-approved', 'disposable', 'historical',
                        dataset_version_id, now()
                    FROM mobius.canonical_release WHERE is_active
                """,
                digest=digest,
            )
            for status in ("queued", "running"):
                reject(
                    db,
                    f"{status} canonical work",
                    "empty canonical queue",
                    setup=f"""
                        INSERT INTO mobius.calc_run
                            (dataset_version_id, variant_id, snapshot, snapshot_hash, engine,
                             status, worker_token, claimed_at, lease_until)
                        SELECT run.dataset_version_id, run.variant_id, run.snapshot,
                               run.snapshot_hash, run.engine, '{status}',
                               CASE WHEN '{status}' = 'running' THEN gen_random_uuid() END,
                               CASE WHEN '{status}' = 'running' THEN now() END,
                               CASE WHEN '{status}' = 'running' THEN now() + interval '1 minute' END
                        FROM mobius.calc_run run
                        JOIN mobius.canonical_release r USING (dataset_version_id)
                        WHERE r.is_active AND run.status = 'succeeded'
                        LIMIT 1
                    """,
                    digest=digest,
                )
            with psycopg.connect(dsn) as enqueue:
                enqueue.execute("LOCK TABLE mobius.calc_run IN ROW EXCLUSIVE MODE")
                try:
                    with db.transaction():
                        configure(db, RELEASE, digest, CONFIRMATION)
                        db.execute(BODY)
                except LockNotAvailable:
                    print("PASS in-flight queue writer prevents rollback", flush=True)
                else:
                    raise AssertionError(
                        "An in-flight queue writer did not block the rollback"
                    )
        finally:
            db.rollback()


if __name__ == "__main__":
    connection = os.environ["MOBIUS_ROLLBACK_REHEARSAL_DSN"]
    config = conninfo_to_dict(connection)
    if (
        config.get("host") not in {"127.0.0.1", "::1"}
        or config.get("hostaddr", config["host"]) != config["host"]
        or not re.fullmatch(
            r"mobius_rollback_rehearsal_[a-z0-9_]+", config.get("dbname", "")
        )
        or os.environ.get("MOBIUS_CONFIRM_DISPOSABLE") != "I_CONFIRM_DISPOSABLE_RESTORE"
    ):
        raise SystemExit(
            "Refusing to run outside an explicitly confirmed loopback restore"
        )
    rehearse(connection)
