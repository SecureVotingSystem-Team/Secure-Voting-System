"""Controlled executor for safe operational recovery actions."""

import sqlite3
from datetime import datetime, timezone

from app.tools.recovery_store import (
    reserve_recovery_attempt,
    complete_recovery_attempt,
)

from flask import has_app_context

from app.agent.recovery_policy import evaluate_recovery_action
from app.tools.monitoring_tools import (
    collect_system_health,
    check_database_health,
    check_flask_health,
)


def repeat_health_check():
    return collect_system_health()


def retry_connectivity_check():
    return {
        "database": check_database_health(),
        "flask": check_flask_health(),
    }


ACTION_HANDLERS = {
    "repeat_health_check": repeat_health_check,
    "retry_connectivity_check": retry_connectivity_check,
}


def execute_recovery_action(action):
    """Execute only explicitly permitted automatic actions."""

    result = {
        "action": action if isinstance(action, str) else "invalid",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "executed": False,
        "status": "blocked",
    }

    if not isinstance(action, str):
        result["message"] = "Invalid recovery action."
        return result

    policy = evaluate_recovery_action(action)

    result["permission"] = policy["permission"]

    if not policy["automatic_execution_allowed"]:
        result["message"] = (
            "Action cannot be executed automatically."
        )
        return result

    handler = ACTION_HANDLERS.get(action)

    if handler is None:
        result["message"] = "No approved action handler."
        return result

    if not has_app_context():
        result["message"] = (
            "Monitoring application context required."
        )
        return result

    try:
        reservation = reserve_recovery_attempt(action)

    except (sqlite3.Error, OSError):
        result["message"] = "Recovery audit store unavailable."
        return result

    if not reservation["allowed"]:
        result["reason"] = reservation["reason"]
        result["message"] = "Recovery attempt restricted."
        return result

    attempt_id = reservation["attempt_id"]
    result["attempt_id"] = attempt_id

    try:
        result["executed"] = True
        result["measurements"] = handler()
        result["status"] = "completed"
        result["message"] = "Operational recheck completed."

    except Exception:
        result["status"] = "failed"
        result["message"] = "Operational recheck failed."

    try:
        complete_recovery_attempt(attempt_id, result)
        result["audit_recorded"] = True

    except (sqlite3.Error, OSError):
        result["audit_recorded"] = False
        result["audit_warning"] = "Unable to finalize recovery audit."

    return result
