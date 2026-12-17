"""Safety policy for controlled operational recovery."""

AUTOMATIC_ACTIONS = frozenset({
    "repeat_health_check",
    "retry_connectivity_check",
})

APPROVAL_REQUIRED_ACTIONS = frozenset({
    "restart_application",
    "inspect_firebase_connectivity",
    "review_firebase_credentials",
    "review_firebase_permissions",
    "inspect_firebase_worker",
    "review_firebase_retry_schedule",
    "inspect_firebase_queue",
    "inspect_firebase_database_protection",
    "investigate_firebase_document_conflict",
    "review_firebase_configuration",
    "review_firebase_service_availability",
    "investigate_firebase_persistence_failure",
    "review_firebase_incident_history",
    "inspect_firebase_health_reporting",
})

EXTERNAL_SUPERVISOR_ACTIONS = frozenset({
    "restart_monitoring",
})


def evaluate_recovery_action(action):
    """Classify a recovery action using a deny-by-default policy."""

    if action in AUTOMATIC_ACTIONS:
        permission = "automatic"

    elif action in APPROVAL_REQUIRED_ACTIONS:
        permission = "administrator_approval"

    elif action in EXTERNAL_SUPERVISOR_ACTIONS:
        permission = "external_supervisor"

    else:
        permission = "prohibited"

    return {
        "action": action,
        "permission": permission,
        "automatic_execution_allowed": (
            permission == "automatic"
        ),
        "administrator_approval_required": (
            permission == "administrator_approval"
        ),
    }
