"""Read-only Firebase recovery recommendation mapping."""

from app.agent.firebase_diagnosis import diagnose_firebase_sync
from app.agent.recovery_policy import evaluate_recovery_action

CATEGORY_ACTIONS = {
    "firebase_authorization_rejected":
        "inspect_firebase_queue",

    "firebase_committed_state_unconfirmed":
        "inspect_firebase_queue",

    "firebase_execution_ownership_failure":
        "inspect_firebase_worker",

    "firebase_failure_marker_ownership":
        "investigate_firebase_persistence_failure",

    "firebase_failure_marker_storage":
        "investigate_firebase_persistence_failure",

    "firebase_invalid_synced_queue_state":
        "inspect_firebase_queue",

    "firebase_unresolved_failure_marker":
        "investigate_firebase_persistence_failure",


    "firebase_payload_privacy_violation":
        "inspect_firebase_queue",
    "firebase_unsafe_configuration":
        "review_firebase_configuration",

    "firebase_database_protection":
        "inspect_firebase_database_protection",

    "firebase_invalid_queue_status":
        "inspect_firebase_queue",

    "firebase_invalid_retry_metadata":
        "inspect_firebase_queue",

    "firebase_persistent_block":
        "inspect_firebase_queue",

    "firebase_persistent_failure":
        "inspect_firebase_queue",

    "firebase_persistent_pause":
        "inspect_firebase_queue",

    "firebase_worker_failure":
        "inspect_firebase_worker",

    "firebase_record_failure":
        "inspect_firebase_queue",

    "firebase_worker_unavailable":
        "inspect_firebase_worker",

    "firebase_stale_heartbeat":
        "inspect_firebase_worker",

    "firebase_retry_scheduled":
        "review_firebase_retry_schedule",

    "firebase_persistent_retry":
        "review_firebase_retry_schedule",

    "firebase_pending_backlog":
        "inspect_firebase_queue",

    "firebase_queue_measurement":
        "inspect_firebase_queue",

    "firebase_connectivity_unverified":
        "inspect_firebase_connectivity",

    "firebase_heartbeat_unavailable":
        "inspect_firebase_health_reporting",

    "firebase_worker_not_started":
        "inspect_firebase_worker",

    "firebase_worker_starting":
        "inspect_firebase_worker",

    "firebase_unknown_worker_state":
        "inspect_firebase_health_reporting",

    "firebase_measurement_failed":
        "inspect_firebase_health_reporting",

    "firebase_authentication_failure":
        "review_firebase_credentials",

    "firebase_permission_failure":
        "review_firebase_permissions",

    "firebase_network_failure":
        "inspect_firebase_connectivity",

    "firebase_request_timeout":
        "inspect_firebase_connectivity",

    "firebase_rate_limit":
        "review_firebase_retry_schedule",

    "firebase_document_conflict":
        "investigate_firebase_document_conflict",

    "firebase_failure_persistence":
        "investigate_firebase_persistence_failure",

    "firebase_worker_start_failure":
        "inspect_firebase_worker",

    "firebase_worker_runtime_failure":
        "inspect_firebase_worker",

    "firebase_unexpected_worker_stop":
        "inspect_firebase_worker",

    "firebase_worker_lock_conflict":
        "inspect_firebase_worker",

    "firebase_cloud_service_failure":
        "review_firebase_service_availability",

    "firebase_unclassified_condition":
        "inspect_firebase_health_reporting",
}


def build_firebase_recovery_recommendation(measurement):
    """Return an inspection recommendation, never execute recovery."""

    if not isinstance(measurement, dict):
        return None

    measurement = dict(measurement)

    if not isinstance(measurement.get("status"), str):
        measurement["status"] = "unknown"

    diagnosis = diagnose_firebase_sync(measurement)

    if diagnosis is None:
        return None

    category = diagnosis["category"]

    action = CATEGORY_ACTIONS.get(
        category,
        "inspect_firebase_health_reporting"
    )

    policy = evaluate_recovery_action(action)

    if (
        policy["permission"] != "administrator_approval"
        or policy["automatic_execution_allowed"]
        or not policy["administrator_approval_required"]
    ):
        return None

    return {
        "component": "firebase_sync",
        "category": category,
        "priority": diagnosis["priority"],
        "action": action,
        "recommendation": diagnosis["recommended_action"],
        "permission": "administrator_approval",
        "administrator_approval_required": True,
        "automatic_execution_allowed": False,
        "recommendation_only": True,
        "executed": False,
        "root_cause_verified": False
    }
