"""Centralized component health coordination."""

from app.agent.notification_engine import build_notifications
from app.agent.firebase_diagnosis import diagnose_firebase_sync

COMPONENTS = {
    "database": "Database",
    "flask": "Application Server",
    "cpu": "CPU",
    "memory": "Memory",
}

ADDITIONAL_COMPONENTS = {
    "face_verification": "Face Verification",
    "cctv": "CCTV Monitoring",
    "chatbot": "AI Chatbot",
}


def coordinate_components(report):
    components = []

    for key, name in COMPONENTS.items():
        measurement = report.get(key, {})

        components.append({
            "component": key,
            "name": name,
            "status": measurement.get("status", "unknown"),
            "monitoring": "active",
            "message": measurement.get(
                "message", "Measurement unavailable."
            ),
        })

    for key, name in ADDITIONAL_COMPONENTS.items():
        measurement = report.get(key, {})

        components.append({
            "component": key,
            "name": name,
            "status": measurement.get("status", "unknown"),
            "monitoring": "passive",
            "message": measurement.get(
                "message", "No recent operational evidence."
            ),
        })

    if "firebase_sync" in report:

        measurement = report["firebase_sync"]

        disabled = (
            measurement.get("enabled") is False
            and measurement.get("reason") == "disabled"
            and measurement.get("status") == "unknown"
        )

        status = measurement.get("status", "unknown")

        if status not in (
            "healthy", "warning", "critical", "unknown"
        ):
            status = "unknown"

        diagnosis = diagnose_firebase_sync(measurement)

        if disabled:
            message = "Firebase synchronization is intentionally disabled."
        elif status == "healthy":
            message = "Recent successful Firebase synchronization verified."
        elif diagnosis is not None:
            message = diagnosis["recommended_action"]
        else:
            message = "Firebase health measurement unavailable."

        components.append({
            "component": "firebase_sync",
            "name": "Firebase Synchronization",
            "status": status,
            "monitoring": "disabled" if disabled else "active",
            "message": message,
        })

    intelligence = report.get("intelligence", {})
    recovery = report.get("recovery", {})
    notifications = build_notifications(report)

    return {
        "available": True,
        "overall_status": report.get(
            "overall_status", "unknown"
        ),
        "total_components": len(components),
        "monitored_components": sum(
            item["monitoring"] != "disabled"
            for item in components
        ),
        "healthy_components": sum(
            item["status"] == "healthy"
            and item["monitoring"] != "disabled"
            for item in components
        ),
        "unmonitored_components": sum(
            item["monitoring"] == "disabled"
            for item in components
        ),
        "components": components,
        "intelligence_available": (
            intelligence.get("available") is True
        ),
        "recovery_available": (
            recovery.get("available") is True
        ),
        "notifications": notifications,
        "automatic_process_restart": False,
    }
