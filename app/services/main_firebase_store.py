
"""Persistent operational state for main Firebase synchronization."""

import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATABASE = (
    PROJECT_ROOT
    / "monitor_logs"
    / "main_firebase_sync.sqlite3"
)


def open_store():

    DATABASE.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row

    return conn


def initialize_store():

    with closing(open_store()) as conn, conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS election_sync_state (
                election_id INTEGER PRIMARY KEY,
                status TEXT NOT NULL
                    CHECK(status IN ('pending', 'synced', 'blocked')),
                retry_count INTEGER NOT NULL DEFAULT 0
                    CHECK(retry_count >= 0),
                last_error TEXT,
                last_success TEXT,
                updated_at TEXT NOT NULL
            )
        """)


def save_sync_state(
    election_id,
    status,
    retry_count=0,
    last_error=None
):

    if type(election_id) is not int or election_id < 1:
        raise ValueError("INVALID_ELECTION_ID")

    if status not in ("pending", "synced", "blocked"):
        raise ValueError("INVALID_SYNC_STATUS")

    if type(retry_count) is not int or retry_count < 0:
        raise ValueError("INVALID_RETRY_COUNT")

    if last_error is not None:
        import re

        if not isinstance(last_error, str) or not re.fullmatch(
            r"[A-Z0-9_]{1,80}", last_error
        ):
            raise ValueError("INVALID_ERROR_CODE")

    now = datetime.now(timezone.utc).isoformat()

    last_success = now if status == "synced" else None

    initialize_store()

    with closing(open_store()) as conn, conn:

        conn.execute("""
            INSERT INTO election_sync_state (
                election_id,
                status,
                retry_count,
                last_error,
                last_success,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)

            ON CONFLICT(election_id) DO UPDATE SET
                status = excluded.status,
                retry_count = excluded.retry_count,
                last_error = excluded.last_error,
                last_success = COALESCE(
                    excluded.last_success,
                    election_sync_state.last_success
                ),
                updated_at = excluded.updated_at
        """, (
            election_id,
            status,
            retry_count,
            last_error,
            last_success,
            now
        ))


def load_sync_states():

    initialize_store()

    with closing(open_store()) as conn:

        rows = conn.execute("""
            SELECT
                election_id,
                status,
                retry_count,
                last_error,
                last_success,
                updated_at
            FROM election_sync_state
        """).fetchall()

        return {
            row["election_id"]: dict(row)
            for row in rows
        }
