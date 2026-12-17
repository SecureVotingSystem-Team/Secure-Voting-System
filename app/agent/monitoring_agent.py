
"""Deterministic operational monitoring agent."""

from app.tools.monitoring_tools import collect_system_health


SEVERITY_ORDER = {
    "healthy": 0,
    "warning": 1,
    "unknown": 2,
    "critical": 3,
}


RECOMMENDATIONS = {
    "database": {
        "warning": (
            "Investigate database response time and resource usage."
        ),
        "critical": (
            "Check database availability and connection configuration."
        ),
        "unknown": (
            "Verify that database monitoring is functioning."
        ),
    },
    "flask": {
        "warning": (
            "Investigate the HTTP response and application routing."
        ),
        "critical": (
            "Check whether Flask is running and inspect application logs."
        ),
        "unknown": (
            "Verify that Flask monitoring is functioning."
        ),
    },
    "cpu": {
        "warning": (
            "Investigate sustained CPU utilization and running processes."
        ),
        "critical": (
            "Investigate critical CPU monitoring conditions."
        ),
        "unknown": (
            "Verify that CPU metrics can be collected."
        ),
    },
    "memory": {
        "warning": (
            "Investigate sustained memory usage and available RAM."
        ),
        "critical": (
            "Investigate critical memory monitoring conditions."
        ),
        "unknown": (
            "Verify that memory metrics can be collected."
        ),
    },
    "firebase_sync": {
        "warning": (
            "Review Firebase worker health, pending records "
            "and synchronization retry conditions."
        ),
        "critical": (
            "Administrator review required for Firebase "
            "synchronization or database protection failures."
        ),
        "unknown": (
            "Verify Firebase worker and synchronization evidence "
            "without assuming current cloud connectivity."
        ),
    },
}


def evaluate_health(report):
    """Evaluate all monitoring components."""

    components = (
        "database",
        "flask",
        "cpu",
        "memory",
        "face_verification",
        "cctv",
        "chatbot",
        "firebase_sync",
    )

    statuses = []
    recommendations = []

    for component in components:

        # Preserve compatibility with older health reports.
        if component == "firebase_sync":

            if component not in report:
                continue

            measurement = report.get(component, {})

            # Intentionally disabled synchronization is excluded
            # from overall operational severity.
            if (
                measurement.get("enabled") is False
                and measurement.get("reason") == "disabled"
                and measurement.get("status") == "unknown"
            ):
                continue

        status = report.get(component, {}).get(
            "status", "unknown"
        )

        # Idle on-demand services should not degrade
        # overall health solely because they are inactive.
        if component in (
            "face_verification", "cctv", "chatbot"
        ) and status == "unknown":
            continue
        statuses.append(status)

        if status != "healthy":
            recommendation = RECOMMENDATIONS.get(
                component, {}
            ).get(status)

            if recommendation:
                recommendations.append(recommendation)

    overall_status = max(
        statuses,
        key=lambda value: SEVERITY_ORDER.get(value, 2),
    )

    if overall_status == "healthy":
        summary = "All configured health checks passed."

    elif overall_status == "warning":
        summary = (
            "One or more components require attention."
        )

    elif overall_status == "unknown":
        summary = (
            "One or more health measurements are unavailable."
        )

    else:
        summary = (
            "One or more critical health checks failed."
        )

    return {
        "overall_status": overall_status,
        "summary": summary,
        "recommendations": recommendations,
    }


def run_monitoring_agent():
    """Run one complete monitoring cycle."""

    report = collect_system_health()
    evaluation = evaluate_health(report)

    return {
        **report,
        **evaluation,
    }
