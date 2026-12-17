
"""Safe local storage for operational health snapshots."""

import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.agent.firebase_diagnosis import (
    diagnose_firebase_sync,
    REASON_RULES,
)
from app.services.firebase_runtime_health import (
    sanitize_error_code,
    WORKER_STATES,
    RECORD_STATES,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
MONITOR_DIRECTORY = PROJECT_ROOT / "monitor_logs"
SNAPSHOT_FILE = MONITOR_DIRECTORY / "latest_health.json"

STALE_AFTER_SECONDS = 30

COMPONENTS = (
    "database", "flask", "cpu", "memory",
    "face_verification", "cctv", "chatbot",
)
VALID_STATUSES = {
    "healthy",
    "warning",
    "critical",
    "unknown",
}


def sanitize_firebase_snapshot(measurement):
    """Restrict Firebase snapshots to approved operational metadata."""

    if not isinstance(measurement, dict):
        raise ValueError("Invalid Firebase measurement")

    status = measurement.get("status")

    if status not in VALID_STATUSES:
        raise ValueError("Invalid Firebase health status")

    def safe_choice(value, allowed):
        return (
            value
            if isinstance(value, str) and value in allowed
            else None
        )

    def safe_bool(value):
        return value if type(value) is bool else None

    def safe_count(value):
        return value if type(value) is int and value >= 0 else None

    def safe_age(value):
        if type(value) not in (int, float):
            return None
        if not 0 <= value <= 10**12:
            return None
        return round(value, 2) if math.isfinite(value) else None

    def safe_timestamp(value):
        if not isinstance(value, str) or len(value) > 64:
            return None
        try:
            return datetime.fromisoformat(value).isoformat()
        except (ValueError, OverflowError):
            return None

    reason = safe_choice(
        measurement.get("reason"),
        set(REASON_RULES) | {
            "disabled",
            "recent_sync_success",
            "unclassified_condition",
        }
    ) or "unclassified_condition"

    result = {
        "status": status,
        "enabled": safe_bool(measurement.get("enabled")),
        "demo_only": safe_bool(measurement.get("demo_only")),
        "reason": reason,
        "error_code": sanitize_error_code(
            measurement.get("error_code")
        ),
        "worker_status": safe_choice(
            measurement.get("worker_status"),
            WORKER_STATES
        ),
        "last_record_status": safe_choice(
            measurement.get("last_record_status"),
            RECORD_STATES
        ),
        "worker_age_seconds": safe_age(
            measurement.get("worker_age_seconds")
        ),
        "success_age_seconds": safe_age(
            measurement.get("success_age_seconds")
        ),
        "last_success_at": safe_timestamp(
            measurement.get("last_success_at")
        ),
        "cloud_connectivity": safe_choice(
            measurement.get("cloud_connectivity"),
            {"unverified", "recent_success"}
        ) or "unverified",
    }

    queue = measurement.get("queue")

    if isinstance(queue, dict):

        safe_queue = {
            key: safe_count(queue.get(key))
            for key in (
                "total_count",
                "pending_count",
                "synced_count",
                "failed_count",
                "retry_count",
                "blocked_count",
                "invalid_retry_count",
                "invalid_status_count",
                "due_count",
            )
        }

        safe_queue.update({
            "available": safe_bool(queue.get("available")),
            "pause_required": safe_bool(
                queue.get("pause_required")
            ),
            "database_protection": safe_choice(
                queue.get("database_protection"),
                {"verified", "failed", "unverified"}
            ) or "unverified",
            "oldest_pending_age_seconds": safe_age(
                queue.get("oldest_pending_age_seconds")
            ),
            "last_synced_at": safe_timestamp(
                queue.get("last_synced_at")
            ),
            "error_code": safe_choice(
                queue.get("error_code"),
                {
                    "DATABASE_PROTECTION_FAILED",
                    "QUEUE_HEALTH_MEASUREMENT_FAILED",
                }
            ),
        })

        result["queue"] = safe_queue

    diagnosis = diagnose_firebase_sync(result)

    if status == "healthy":
        message = "Recent successful Firebase synchronization verified."
    elif (
        status == "unknown"
        and result["enabled"] is False
        and reason == "disabled"
    ):
        message = "Firebase synchronization is intentionally disabled."
    elif diagnosis is not None:
        message = diagnosis["recommended_action"]
    else:
        message = "Firebase health measurement unavailable."

    result["message"] = message

    return result



def sanitize_main_firebase_snapshot(measurement):
    """Allow only approved main worker health metadata."""

    if not isinstance(measurement, dict):
        raise ValueError("Invalid main Firebase measurement")

    result = {}

    for key in ("synced", "blocked", "pending", "retry_attempts"):
        value = measurement.get(key)
        result[key] = (
            value if type(value) is int and value >= 0 else None
        )

    for key in ("available", "worker_running", "retrying"):
        value = measurement.get(key)
        result[key] = value if type(value) is bool else None

    age = measurement.get("worker_age_seconds")

    result["worker_age_seconds"] = (
        round(age, 2)
        if type(age) in (int, float)
        and 0 <= age <= 10**12
        and math.isfinite(age)
        else None
    )

    result["last_success"] = None
    timestamp = measurement.get("last_success")

    if isinstance(timestamp, str) and len(timestamp) <= 64:
        try:
            parsed = datetime.fromisoformat(timestamp)
            if parsed.tzinfo is not None:
                result["last_success"] = parsed.isoformat()
        except (ValueError, OverflowError):
            pass

    if result["available"] is not True:
        status = "unknown"
        message = "Main Firebase worker status unavailable."

    elif result["worker_running"] is False:
        status = "critical"
        message = "Main Firebase worker stopped."

    elif result["worker_running"] is not True:
        status = "unknown"
        message = "Main Firebase worker state unavailable."

    elif (
        result["worker_age_seconds"] is None
        or result["worker_age_seconds"] > 360
    ):
        status = "warning"
        message = "Main Firebase worker heartbeat is stale."

    elif result["retrying"] is True:
        status = "warning"
        message = "Main Firebase synchronization retry pending."

    elif (result["blocked"] or 0) > 0:
        status = "warning"
        message = "One or more election exports withheld."

    else:
        status = "healthy"
        message = "Main Firebase worker is operational."

    result["status"] = status
    result["message"] = message

    return result


def save_health_snapshot(report):
    """Atomically save an approved monitoring report."""

    MONITOR_DIRECTORY.mkdir(
        parents=True,
        exist_ok=True,
    )

    safe_report = {
        "checked_at": report["checked_at"],
        "overall_status": report["overall_status"],
        "summary": report["summary"],
        "intelligence": report.get(
            "intelligence", {"available": False}
        ),
        "recovery": report.get("recovery", {"available": False}),
        "coordination": report.get("coordination", {"available": False}),
        "database": report["database"],
        "flask": report["flask"],
        "cpu": report["cpu"],
        "memory": report["memory"],
        "face_verification": report["face_verification"],
        "cctv": report["cctv"],
        "chatbot": report["chatbot"],
    }

    if "firebase_sync" in report:
        safe_report["firebase_sync"] = sanitize_firebase_snapshot(
            report["firebase_sync"]
        )

    if "main_firebase_sync" in report:
        safe_report["main_firebase_sync"] = (
            sanitize_main_firebase_snapshot(
                report["main_firebase_sync"]
            )
        )

    # Write to a temporary file first so the dashboard
    # never reads a half-written JSON snapshot.
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=MONITOR_DIRECTORY,
            prefix=".health_",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:

            temp_path = Path(temporary_file.name)

            json.dump(safe_report, temporary_file)

            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temp_path, SNAPSHOT_FILE)

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def unavailable_response(message):
    """Return a safe response when monitoring is unavailable."""

    return {
        "available": False,
        "overall_status": "unknown",
        "message": message,
    }


def load_health_snapshot():
    """Read the latest report and reject stale or invalid data."""

    if not SNAPSHOT_FILE.is_file():
        return unavailable_response(
            "No monitoring report is available yet."
        )

    try:
        if SNAPSHOT_FILE.stat().st_size > 65536:
            raise ValueError("Snapshot too large")

        with SNAPSHOT_FILE.open(
            "r",
            encoding="utf-8",
        ) as snapshot_file:

            report = json.load(snapshot_file)

        if not isinstance(report, dict):
            raise ValueError("Invalid snapshot")

        checked_at = datetime.fromisoformat(
            report["checked_at"]
        )

        if checked_at.tzinfo is None:
            raise ValueError("Timestamp has no timezone")

        now = datetime.now(timezone.utc)

        age_seconds = (
            now - checked_at.astimezone(timezone.utc)
        ).total_seconds()

        if age_seconds < -5:
            raise ValueError("Timestamp is in the future")

        if report["overall_status"] not in VALID_STATUSES:
            raise ValueError("Invalid overall status")

        for component in COMPONENTS:
            if (
                not isinstance(report.get(component), dict)
                or report[component].get("status")
                not in VALID_STATUSES
            ):
                raise ValueError("Invalid component")

        firebase = {}

        if "firebase_sync" in report:
            firebase["firebase_sync"] = sanitize_firebase_snapshot(
                report["firebase_sync"]
            )

        if "main_firebase_sync" in report:
            firebase["main_firebase_sync"] = (
                sanitize_main_firebase_snapshot(
                    report["main_firebase_sync"]
                )
            )

        if age_seconds > STALE_AFTER_SECONDS:
            return {
                "available": False,
                "overall_status": "stale",
                "checked_at": report["checked_at"],
                "age_seconds": round(age_seconds, 1),
                "message": (
                    "Monitoring data is stale. "
                    "Check whether the monitoring process is running."
                ),
            }

        return {
            "available": True,
            "overall_status": report["overall_status"],
            "checked_at": report["checked_at"],
            "age_seconds": round(age_seconds, 1),
            "summary": str(report["summary"])[:200],
            "intelligence": report.get(
                "intelligence", {"available": False}
            ),
            "recovery": report.get("recovery", {"available": False}),
            "coordination": report.get("coordination", {"available": False}),
            "database": report["database"],
            "flask": report["flask"],
            "cpu": report["cpu"],
            "memory": report["memory"],
            "face_verification": report["face_verification"],
            "cctv": report["cctv"],
            "chatbot": report["chatbot"],
            **firebase,
        }

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        json.JSONDecodeError,
    ):
        return unavailable_response(
            "Monitoring data is unavailable or invalid."
        )
