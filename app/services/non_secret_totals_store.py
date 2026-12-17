"""Persistent operational state for non-secret final totals."""

import re
from contextlib import closing
from datetime import datetime, timezone

from app.services.main_firebase_store import open_store


def initialize_totals_store():

    with closing(open_store()) as conn, conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS non_secret_totals_state (
                election_id INTEGER PRIMARY KEY,
                status TEXT NOT NULL
                    CHECK(status IN ('pending', 'synced', 'blocked')),
                retry_count INTEGER NOT NULL DEFAULT 0
                    CHECK(retry_count >= 0),
                last_error TEXT,
                next_retry_at TEXT,
                last_success TEXT,
                updated_at TEXT NOT NULL
            )
        """)


def save_totals_state(
    election_id,
    status,
    retry_count=0,
    last_error=None,
    next_retry_at=None
):

    if type(election_id) is not int or election_id < 1:
        raise ValueError("INVALID_ELECTION_ID")

    if status not in ("pending", "synced", "blocked"):
        raise ValueError("INVALID_SYNC_STATUS")

    if type(retry_count) is not int or retry_count < 0:
        raise ValueError("INVALID_RETRY_COUNT")

    if last_error is not None:

        if not isinstance(last_error, str) or not re.fullmatch(
            r"[A-Z0-9_]{1,80}", last_error
        ):
            raise ValueError("INVALID_ERROR_CODE")

    if next_retry_at is not None:

        if status != "pending":
            raise ValueError("INVALID_RETRY_STATUS")

        if not isinstance(next_retry_at, datetime):
            raise ValueError("INVALID_RETRY_TIME")

        if next_retry_at.utcoffset() is None:
            raise ValueError("INVALID_RETRY_TIMEZONE")

        next_retry_at = next_retry_at.astimezone(
            timezone.utc
        ).isoformat()

    now = datetime.now(timezone.utc).isoformat()

    last_success = now if status == "synced" else None

    initialize_totals_store()

    with closing(open_store()) as conn, conn:

        conn.execute("""
            INSERT INTO non_secret_totals_state (
                election_id,
                status,
                retry_count,
                last_error,
                next_retry_at,
                last_success,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(election_id) DO UPDATE SET
                status = excluded.status,
                retry_count = excluded.retry_count,
                last_error = excluded.last_error,
                next_retry_at = excluded.next_retry_at,
                last_success = COALESCE(
                    excluded.last_success,
                    non_secret_totals_state.last_success
                ),
                updated_at = excluded.updated_at
        """, (
            election_id,
            status,
            retry_count,
            last_error,
            next_retry_at,
            last_success,
            now
        ))


def load_totals_states():

    initialize_totals_store()

    with closing(open_store()) as conn:

        rows = conn.execute("""
            SELECT
                election_id,
                status,
                retry_count,
                last_error,
                next_retry_at,
                last_success,
                updated_at
            FROM non_secret_totals_state
        """).fetchall()

        return {
            row["election_id"]: dict(row)
            for row in rows
        }
