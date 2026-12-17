"""Read-only historical operational incident analysis."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app.tools.incident_store import INCIDENT_DB

COMPONENTS = (
    "database", "flask", "cpu", "memory",
    "face_verification", "cctv", "chatbot",
    "firebase_sync",
)

LOOKBACK_HOURS = 24
RECURRING_THRESHOLD = 3


def analyze_incident_history(report=None):
    """Identify recurring problems using monitoring history."""

    measurement = (
        report.get("firebase_sync", {})
        if isinstance(report, dict)
        else {}
    )

    firebase_enabled = (
        isinstance(measurement, dict)
        and measurement.get("enabled") is True
    )

    now = datetime.now(timezone.utc)
    cutoff = (
        now - timedelta(hours=LOOKBACK_HOURS)
    ).isoformat()

    result = {
        "available": False,
        "lookback_hours": LOOKBACK_HOURS,
        "recurring_threshold": RECURRING_THRESHOLD,
        "total_incidents": 0,
        "recurring_count": 0,
        "historical_recurring_count": 0,
        "components": [],
    }

    try:
        uri = INCIDENT_DB.resolve().as_uri() + "?mode=ro"

        with closing(
            sqlite3.connect(uri, uri=True, timeout=2)
        ) as connection:

            connection.row_factory = sqlite3.Row

            rows = connection.execute(
                """
                SELECT
                    component,
                    COUNT(*) AS incident_count,
                    SUM(
                        CASE WHEN severity = 'critical'
                        THEN 1 ELSE 0 END
                    ) AS critical_count,
                    SUM(
                        CASE WHEN state = 'active'
                        THEN 1 ELSE 0 END
                    ) AS active_count,
                    MAX(last_seen_at) AS last_seen_at
                FROM incidents
                WHERE started_at >= ?
                  AND component IN (
                      'database', 'flask', 'cpu', 'memory',
                      'face_verification', 'cctv', 'chatbot',
                      'firebase_sync'
                  )
                GROUP BY component
                """,
                (cutoff,),
            ).fetchall()

        history = {
            row["component"]: dict(row)
            for row in rows
        }

        for component in COMPONENTS:
            data = history.get(component, {})

            count = data.get("incident_count", 0)
            historical_recurring = count >= RECURRING_THRESHOLD

            eligible = (
                component != "firebase_sync"
                or firebase_enabled
            )

            recurring = historical_recurring and eligible

            result["components"].append({
                "component": component,
                "incident_count": count,
                "critical_count": data.get("critical_count", 0),
                "active_count": data.get("active_count", 0),
                "last_seen_at": data.get("last_seen_at"),
                "recurring": recurring,
                "historical_recurring": historical_recurring,
                "recommendation_eligible": eligible,
                "recommendation": (
                    "Historical evidence retained; "
                    "Firebase recurring recommendations suspended."
                    if not eligible
                    else (
                        "Investigate repeated operational failures."
                        if recurring
                        else "Continue routine monitoring."
                    )
                ),
            })

            result["total_incidents"] += count
            result["recurring_count"] += int(recurring)
            result["historical_recurring_count"] += int(
                historical_recurring
            )

        result["available"] = True

    except (sqlite3.Error, OSError, ValueError):
        result["message"] = "Incident history is unavailable."

    return result
