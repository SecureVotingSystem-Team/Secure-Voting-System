"""Read-only operational diagnosis engine.

Produces evidence-based recommendations without executing
recovery actions or accessing election and voter records.
"""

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

DIAGNOSIS_RULES = {
    "database": {
        "warning": {
            "category": "database_latency",
            "possible_causes": [
                "Database contention",
                "High disk or system resource usage",
            ],
            "action": (
                "Inspect database latency and system resources."
            ),
        },
        "critical": {
            "category": "database_unavailable",
            "possible_causes": [
                "Database file unavailable",
                "Connection or permission failure",
            ],
            "action": (
                "Verify database availability and permissions. "
                "Do not modify election or voting records."
            ),
        },
    },
    "flask": {
        "warning": {
            "category": "application_degradation",
            "possible_causes": [
                "Slow request processing",
                "Application routing issue",
            ],
            "action": (
                "Inspect Waitress and application logs."
            ),
        },
        "critical": {
            "category": "application_failure",
            "possible_causes": [
                "Application server unavailable",
                "Application processing error",
            ],
            "action": (
                "Verify the server process and inspect logs "
                "before considering a controlled restart."
            ),
        },
    },
    "cpu": {
        "warning": {
            "category": "high_cpu_usage",
            "possible_causes": [
                "CPU-intensive application workload",
                "Background system processes",
            ],
            "action": (
                "Identify high-CPU processes and determine "
                "whether utilization remains elevated."
            ),
        },
    },
    "memory": {
        "warning": {
            "category": "high_memory_usage",
            "possible_causes": [
                "High application memory consumption",
                "Other running applications",
            ],
            "action": (
                "Inspect process memory usage and available RAM."
            ),
        },
    },
}


def diagnose_component(component, measurement):
    """Classify one measured operational problem."""

    if component == "firebase_sync":
        return diagnose_firebase_sync(measurement)

    status = measurement.get("status", "unknown")

    if status == "healthy":
        return None

    if status not in PRIORITIES:
        status = "unknown"

    rule = DIAGNOSIS_RULES.get(component, {}).get(status)

    if rule is None:
        rule = {
            "category": "unclassified_condition",
            "possible_causes": [
                "Monitoring or component failure requiring investigation"
            ],
            "action": (
                "Verify the measurement and inspect component logs."
            ),
        }

    evidence = {
        "status": status,
        "message": measurement.get("message", ""),
    }

    for key in (
        "latency_ms",
        "http_status",
        "usage_percent",
        "available_mb",
    ):
        if key in measurement:
            evidence[key] = measurement[key]

    return {
        "component": component,
        "severity": status,
        "priority": PRIORITIES[status],
        "category": rule["category"],
        "evidence": evidence,
        "possible_causes": rule["possible_causes"],
        "root_cause_verified": False,
        "recommended_action": rule["action"],
        "automatic_execution_allowed": False,
    }


def analyze_relationships(report):
    """Identify related symptoms without assuming causation."""

    relationships = []

    database = report.get("database", {}).get("status")
    flask = report.get("flask", {}).get("status")
    cpu = report.get("cpu", {}).get("status")
    memory = report.get("memory", {}).get("status")

    problems = ("warning", "critical")

    if database in problems and flask in problems:
        relationships.append({
            "components": ["database", "flask"],
            "hypothesis": (
                "Database degradation may contribute "
                "to application degradation."
            ),
            "verified": False,
        })

    if cpu in problems and flask in problems:
        relationships.append({
            "components": ["cpu", "flask"],
            "hypothesis": (
                "CPU pressure may contribute "
                "to application response problems."
            ),
            "verified": False,
        })

    if memory in problems and flask in problems:
        relationships.append({
            "components": ["memory", "flask"],
            "hypothesis": (
                "Memory pressure may contribute "
                "to application response problems."
            ),
            "verified": False,
        })

    return relationships


def diagnose_system(report):
    """Generate a complete read-only operational diagnosis."""

    diagnoses = []

    for component in COMPONENTS:

        # Older reports may not include Firebase health.
        if component == "firebase_sync" and component not in report:
            continue

        if component in ("face_verification", "cctv", "chatbot"):
            if report.get(component, {}).get("status", "unknown") == "unknown":
                continue

        diagnosis = diagnose_component(
            component,
            report.get(component, {}),
        )

        if diagnosis is not None:
            diagnoses.append(diagnosis)

    diagnoses.sort(key=lambda item: item["priority"])

    if not diagnoses:
        decision = "continue_monitoring"

    elif any(
        item["severity"] == "critical"
        for item in diagnoses
    ):
        decision = "urgent_administrator_review"

    else:
        decision = "investigate_and_monitor"

    return {
        "checked_at": report.get("checked_at"),
        "issue_count": len(diagnoses),
        "diagnoses": diagnoses,
        "relationships": analyze_relationships(report),
        "decision": decision,
        "automatic_execution_allowed": False,
    }
