"""Integrated operational validation for Secure Voting System."""

import sys
import importlib.util
from urllib.request import urlopen

from app.tools.health_snapshot import load_health_snapshot


passed = 0
failed = 0


def verify(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


print("=" * 60)
print("SECURE VOTING SYSTEM - INTEGRATED VALIDATION")
print("=" * 60)

print("\n1. CENTRAL AGENT MODULES")

modules = (
    "app.agent.monitoring_agent",
    "app.agent.diagnosis_engine",
    "app.agent.incident_analyzer",
    "app.agent.decision_engine",
    "app.agent.recovery_policy",
    "app.agent.recovery_executor",
    "app.agent.recovery_guard",
    "app.agent.recovery_controller",
    "app.agent.notification_engine",
    "app.agent.component_coordinator",
    "app.tools.incident_store",
    "app.tools.recovery_store",
    "app.tools.health_snapshot",
)

for module in modules:
    verify(
        module,
        importlib.util.find_spec(module) is not None
    )


print("\n2. APPLICATION AVAILABILITY")

try:
    with urlopen(
        "http://127.0.0.1:5000/",
        timeout=5
    ) as response:

        verify(
            "Application HTTP response",
            response.status == 200
        )

        verify(
            "Waitress server",
            "waitress" in response.headers.get(
                "Server", ""
            ).lower()
        )

except Exception:
    verify("Application availability", False)


print("\n3. LIVE MONITORING")

report = load_health_snapshot()

verify(
    "Monitoring snapshot available",
    report.get("available") is True
)

verify(
    "Monitoring snapshot fresh",
    report.get("available") is True
    and -5 <= report.get("age_seconds", 999) <= 30
)

for component in ("database", "flask", "cpu", "memory"):
    status = report.get(component, {}).get(
        "status", "unknown"
    )

    verify(
        f"{component} measurement available",
        status in ("healthy", "warning", "critical")
    )

    print(f"       Current status: {status}")

verify(
    "Database connectivity healthy",
    report.get("database", {}).get("status") == "healthy"
)

verify(
    "Application server healthy",
    report.get("flask", {}).get("status") == "healthy"
)


print("\n4. INTELLIGENT DECISION-MAKING")

intelligence = report.get("intelligence", {})

verify(
    "Intelligence available",
    intelligence.get("available") is True
)

verify(
    "Diagnosis engine available",
    intelligence.get("diagnosis", {}).get(
        "available"
    ) is True
)

verify(
    "Incident analysis available",
    intelligence.get("history", {}).get(
        "available"
    ) is True
)

verify(
    "Decision engine available",
    bool(intelligence.get("decision", {}).get("decision"))
)


print("\n5. CONTROLLED RECOVERY")

recovery = report.get("recovery", {})

verify(
    "Recovery controller available",
    recovery.get("available") is True
)

if report.get("overall_status") == "healthy":
    verify(
        "No unnecessary recovery",
        recovery.get("status") == "not_required"
        and recovery.get("executed") is False
    )

from app.agent.recovery_policy import evaluate_recovery_action

for action in (
    "modify_vote",
    "modify_election",
    "change_results",
    "bypass_authentication",
    "bypass_biometrics",
    "terminate_process",
    "restart_application",
):

    verify(
        f"Automatic {action} prohibited",
        evaluate_recovery_action(action).get(
            "automatic_execution_allowed"
        ) is False
    )


print("\n6. COORDINATION AND NOTIFICATIONS")

coordination = report.get("coordination", {})

verify(
    "Component coordination available",
    coordination.get("available") is True
)

verify(
    "Component inventory available",
    coordination.get("total_components") == 7
)

verify(
    "Complete monitoring coverage",
    coordination.get("monitored_components") == 7
    and coordination.get("unmonitored_components") == 0
)

verify(
    "Automatic process restart disabled",
    coordination.get("automatic_process_restart") is False
)

notifications = coordination.get("notifications", {})

verify(
    "Notification engine available",
    notifications.get("available") is True
)

print(
    "Current notifications:",
    notifications.get("total_notifications", "Unavailable")
)

print("\n7. CURRENT MONITORING LIMITATIONS")

for component in coordination.get("components", []):
    if component.get("monitoring") == "passive":
        print(
            "[LIMITATION]",
            component.get("name"),
            "- Passive monitoring; requires recent operational evidence"
        )


print("\n" + "=" * 60)
print("VALIDATION SUMMARY")
print("=" * 60)

print("Passed:", passed)
print("Failed:", failed)
print("Total checks:", passed + failed)

if failed == 0:
    print("\nFINAL INTEGRATED VALIDATION: PASSED")
else:
    print("\nFINAL INTEGRATED VALIDATION: FAILED")

sys.exit(0 if failed == 0 else 1)
