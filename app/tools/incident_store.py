
"""Separate SQLite storage for operational incidents.

This module never accesses the voting database.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from contextlib import closing

from app.agent.firebase_diagnosis import diagnose_firebase_sync

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INCIDENT_DB = PROJECT_ROOT / "monitor_logs" / "incidents.sqlite3"

COMPONENTS = (
    "database", "flask", "cpu", "memory",
    "face_verification", "cctv", "chatbot",
    "firebase_sync",
)
PROBLEM_STATUSES = ("warning", "critical")
VALID_STATUSES = ("healthy", "warning", "critical", "unknown")

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    started_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    resolved_at TEXT,
    state TEXT NOT NULL DEFAULT 'active'
        CHECK (state IN ('active', 'resolved'))
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_incident_per_component
ON incidents(component)
WHERE state = 'active';
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    INCIDENT_DB.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        INCIDENT_DB,
        timeout=5,
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")

    return connection


def initialize_incident_store():
    """Create the monitoring-only SQLite schema."""

    with closing(connect()) as connection, connection:
        connection.executescript(SCHEMA)


def record_incidents(report):
    """Open, update, or resolve incidents using measured status.

    A healthy reading resolves an active incident.
    An unknown reading does not imply recovery.
    """

    initialize_incident_store()

    checked_at = report["checked_at"]

    with closing(connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")

        for component in COMPONENTS:

            # Preserve compatibility with older reports.
            if component == "firebase_sync" and component not in report:
                continue

            measurement = report[component]
            status = measurement["status"]

            if status not in VALID_STATUSES:
                raise ValueError("Invalid health status")

            existing = connection.execute(
                """
                SELECT id, severity, message
                FROM incidents
                WHERE component = ?
                  AND state = 'active'
                """,
                (component,),
            ).fetchone()

            if status in PROBLEM_STATUSES:
                # Messages are supplied by our deterministic
                # monitoring tools, not by an AI model.
                if component == "firebase_sync":

                    diagnosis = diagnose_firebase_sync(measurement)

                    if diagnosis is None:
                        raise ValueError("Invalid Firebase incident diagnosis")

                    message = (
                        diagnosis["category"]
                        + ": "
                        + diagnosis["recommended_action"]
                    )[:200]

                else:

                    message = str(
                        measurement.get("message", "Operational warning.")
                    )[:200]

                if existing is None:
                    connection.execute(
                        """
                        INSERT INTO incidents (
                            component, severity, message,
                            started_at, last_seen_at, state
                        )
                        VALUES (?, ?, ?, ?, ?, 'active')
                        """,
                        (
                            component,
                            status,
                            message,
                            checked_at,
                            checked_at,
                        ),
                    )

                else:
                    connection.execute(
                        """
                        UPDATE incidents
                        SET severity = ?,
                            message = ?,
                            last_seen_at = ?
                        WHERE id = ?
                        """,
                        (
                            status,
                            message,
                            checked_at,
                            existing["id"],
                        ),
                    )

            elif status == "healthy" and existing is not None:
                connection.execute(
                    """
                    UPDATE incidents
                    SET state = 'resolved',
                        resolved_at = ?,
                        last_seen_at = ?
                    WHERE id = ?
                    """,
                    (
                        checked_at,
                        checked_at,
                        existing["id"],
                    ),
                )

            # For unknown status, preserve the current incident
            # without claiming that the component recovered.


def get_incident_history(limit=30):
    """Return a bounded list of incidents for the admin API."""

    initialize_incident_store()

    limit = max(1, min(int(limit), 50))

    with closing(connect()) as connection, connection:
        rows = connection.execute(
            """
            SELECT
                id, component, severity, message,
                started_at, last_seen_at,
                resolved_at, state
            FROM incidents
            ORDER BY
                CASE WHEN state = 'active' THEN 0 ELSE 1 END,
                started_at DESC,
                id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        active_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM incidents
            WHERE state = 'active'
            """
        ).fetchone()[0]

    return {
        "available": True,
        "active_count": active_count,
        "incidents": [
            dict(row)
            for row in rows
        ],
    }

def cleanup_old_incidents(retention_days=90):
    """Delete only resolved incidents older than the retention period."""

    from datetime import timedelta

    if not isinstance(retention_days, int) or retention_days < 1:
        raise ValueError("retention_days must be a positive integer")

    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=retention_days)
    ).isoformat()

    initialize_incident_store()

    with closing(connect()) as connection, connection:
        cursor = connection.execute(
            """
            DELETE FROM incidents
            WHERE state = 'resolved'
              AND resolved_at IS NOT NULL
              AND resolved_at < ?
            """,
            (cutoff,),
        )

        return cursor.rowcount
