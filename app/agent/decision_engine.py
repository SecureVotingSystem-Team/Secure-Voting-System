"""Deterministic operational decision engine.

Combines current diagnosis and historical incident evidence.
Never executes recovery actions.
"""

from app.agent.firebase_recovery import (
    build_firebase_recovery_recommendation,
)
from app.agent.recovery_policy import evaluate_recovery_action


COMPONENT_ACTIONS = {
    "database": (
        "Review database connectivity, latency and permissions."
    ),
    "flask": (
        "Review application logs and distinguish planned "
        "restarts from unexpected downtime."
    ),
    "cpu": (
        "Identify high-CPU processes and investigate "
        "repeated utilization spikes."
    ),
    "memory": (
        "Review process memory consumption and available RAM."
    ),
    "firebase_sync": (
        "Review Firebase synchronization incident history, "
        "worker health, connectivity, permissions and queue status. "
        "Investigate unresolved failures before authorizing recovery."
    ),
}


def make_decision(diagnosis, history, report=None):
    """Determine the safest operational response."""

    issues = diagnosis.get("diagnoses", [])

    history_available = history.get("available") is True

    recurring = [
        item
        for item in history.get("components", [])
        if item.get("recurring")
        and (
            item.get("component") != "firebase_sync"
            or item.get("recommendation_eligible") is True
        )
    ] if history_available else []

    actions = []

    for issue in issues:
        actions.append({
            "component": issue["component"],
            "priority": issue["priority"],
            "reason": "Current operational issue",
            "action": issue["recommended_action"],
        })

    for item in recurring:
        component = item["component"]

        if not any(
            action["component"] == component
            for action in actions
        ):
            actions.append({
                "component": component,
                "priority": "P3",
                "reason": (
                    f"{item['incident_count']} incidents "
                    f"within {history['lookback_hours']} hours"
                ),
                "action": COMPONENT_ACTIONS.get(
                    component,
                    "Review operational incident history."
                ),
            })

    if any(
        issue["severity"] == "critical"
        for issue in issues
    ):
        decision = "urgent_administrator_review"
        priority = "P1"

    elif any(
        issue["severity"] == "warning"
        for issue in issues
    ):
        decision = "investigate_current_warning"
        priority = "P2"

    elif issues:
        decision = "verify_monitoring_availability"
        priority = "P3"

    elif recurring:
        decision = "investigate_recurring_incidents"
        priority = "P3"

    elif not history_available:
        decision = "continue_monitoring_with_limited_history"
        priority = "P3"

    else:
        decision = "continue_monitoring"
        priority = "normal"

    # Firebase recovery recommendations are advisory metadata.
    # Never forward these identifiers to the recovery executor.
    measurement = (
        report.get("firebase_sync")
        if isinstance(report, dict)
        else None
    )

    for action in actions:

        if action["component"] != "firebase_sync":
            continue

        if action["reason"] == "Current operational issue":

            recommendation = (
                build_firebase_recovery_recommendation(
                    measurement
                )
            )

            if (
                recommendation is not None
                and recommendation["priority"] == action["priority"]
            ):
                action["recovery_recommendation"] = recommendation

        elif (
            isinstance(measurement, dict)
            and measurement.get("enabled") is True
        ):

            identifier = "review_firebase_incident_history"
            policy = evaluate_recovery_action(identifier)

            if (
                policy["permission"] == "administrator_approval"
                and policy["administrator_approval_required"] is True
                and policy["automatic_execution_allowed"] is False
            ):
                action["recovery_recommendation"] = {
                    "component": "firebase_sync",
                    "category": "firebase_recurring_incidents",
                    "priority": "P3",
                    "action": identifier,
                    "recommendation": (
                        "Review repeated Firebase synchronization "
                        "incidents before authorizing recovery."
                    ),
                    "permission": "administrator_approval",
                    "administrator_approval_required": True,
                    "automatic_execution_allowed": False,
                    "recommendation_only": True,
                    "executed": False,
                    "root_cause_verified": False
                }

    actions.sort(key=lambda item: item["priority"])

    return {
        "decision": decision,
        "priority": priority,
        "current_issue_count": len(issues),
        "recurring_component_count": len(recurring),
        "history_available": history_available,
        "recommended_actions": actions,
        "administrator_review_required": decision != "continue_monitoring",
        "automatic_execution_allowed": False,
    }
