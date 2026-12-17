"""Automatic controller for restricted operational recovery."""

from app.agent.recovery_executor import execute_recovery_action

COMPONENTS = ("database", "flask", "cpu", "memory")


def select_recovery_action(report):
    """Select a safe recheck based on current measurements."""

    for component in ("database", "flask"):
        status = report.get(component, {}).get(
            "status", "unknown"
        )

        if status in ("warning", "critical"):
            return "retry_connectivity_check"

    for component in COMPONENTS:
        status = report.get(component, {}).get(
            "status", "unknown"
        )

        if status != "healthy":
            return "repeat_health_check"

    return None


def run_recovery_controller(report):
    """Perform a protected recheck only when required."""

    action = select_recovery_action(report)

    if action is None:
        return {
            "available": True,
            "action": None,
            "executed": False,
            "status": "not_required",
            "message": "No automatic recovery required.",
        }

    result = execute_recovery_action(action)

    result["available"] = True

    return result
