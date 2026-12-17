"""Centralized operational notifications."""

from app.agent.firebase_diagnosis import diagnose_firebase_sync


COMPONENTS = (
    "database", "flask", "cpu", "memory",
    "face_verification", "cctv", "chatbot",
    "firebase_sync",
)

PRIORITIES = {
    "critical": "P1",
    "warning": "P2",
    "unknown": "P3",
}


def build_notifications(report):
    notifications = []

    for component in COMPONENTS:
        measurement = report.get(component, {})
        status = measurement.get("status", "unknown")

        if component == "firebase_sync":

            if component not in report:
                continue

            diagnosis = diagnose_firebase_sync(measurement)

            if diagnosis is None:
                continue

            notifications.append({
                "source": component,
                "priority": diagnosis["priority"],
                "category": "operational_health",
                "message": diagnosis["recommended_action"],
            })

            continue

        if component in ("face_verification", "cctv", "chatbot"):
            if status == "unknown":
                continue

        if status == "healthy":
            continue

        notifications.append({
            "source": component,
            "priority": PRIORITIES.get(status, "P3"),
            "category": "operational_health",
            "message": measurement.get(
                "message", "Measurement unavailable."
            ),
        })

    intelligence = report.get("intelligence", {})
    decision = intelligence.get("decision", {})

    if decision.get("decision") == "investigate_recurring_incidents":
        notifications.append({
            "source": "central_agent",
            "priority": "P3",
            "category": "recurring_incidents",
            "message": "Repeated operational incidents require review.",
        })

    recovery = report.get("recovery", {})

    if recovery.get("audit_recorded") is False:
        notifications.append({
            "source": "recovery",
            "priority": "P2",
            "category": "audit_failure",
            "message": "Recovery audit recording failed.",
        })

    if recovery.get("status") == "failed":
        notifications.append({
            "source": "recovery",
            "priority": "P2",
            "category": "recovery_failure",
            "message": "Automatic operational recheck failed.",
        })

    if recovery.get("reason") == "retry_limit_reached":
        notifications.append({
            "source": "recovery",
            "priority": "P2",
            "category": "retry_limit",
            "message": "Recovery retry limit reached. Review required.",
        })

    notifications.sort(
        key=lambda item: item["priority"]
    )

    return {
        "available": True,
        "total_notifications": len(notifications),
        "critical_count": sum(
            item["priority"] == "P1"
            for item in notifications
        ),
        "warning_count": sum(
            item["priority"] == "P2"
            for item in notifications
        ),
        "notifications": notifications,
    }
