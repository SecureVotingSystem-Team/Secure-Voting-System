"""Deterministic, read-only Firebase operational diagnosis."""

from app.services.firebase_runtime_health import (
    sanitize_error_code
)


PRIORITIES = {
    "critical": "P1",
    "warning": "P2",
    "unknown": "P3"
}


REASON_RULES = {

    "unsafe_configuration": (
        "firebase_unsafe_configuration",
        "Synthetic-only synchronization protection is not enabled.",
        "Keep synchronization inactive and review configuration."
    ),

    "database_protection_failed": (
        "firebase_database_protection",
        "Required database security protections may be unavailable.",
        "Inspect database protections without modifying voting records."
    ),

    "invalid_queue_status": (
        "firebase_invalid_queue_status",
        "Unexpected persistent queue metadata.",
        "Request administrator review of queue integrity."
    ),

    "invalid_retry_metadata": (
        "firebase_invalid_retry_metadata",
        "Inconsistent synchronization retry metadata.",
        "Inspect retry metadata without resetting queue records."
    ),

    "persistent_blocked_records": (
        "firebase_persistent_block",
        "Unresolved blocked synchronization records.",
        "Investigate the persistent block before authorized recovery."
    ),

    "persistent_failed_records": (
        "firebase_persistent_failure",
        "Unresolved permanent synchronization failures.",
        "Investigate failed records without deleting or replaying them."
    ),

    "persistent_pause_required": (
        "firebase_persistent_pause",
        "Persistent synchronization protection requires intervention.",
        "Preserve the synchronization pause and request review."
    ),

    "worker_failure": (
        "firebase_worker_failure",
        "Synchronization worker reported a failure.",
        "Inspect sanitized worker evidence and operational logs."
    ),

    "record_failure": (
        "firebase_record_failure",
        "Synchronization record processing reported a failure.",
        "Investigate the failure before authorized recovery."
    ),

    "worker_unavailable": (
        "firebase_worker_unavailable",
        "Enabled synchronization worker is unavailable.",
        "Inspect worker lifecycle without automatically restarting it."
    ),

    "stale_heartbeat": (
        "firebase_stale_heartbeat",
        "Worker heartbeat exceeded the configured freshness limit.",
        "Inspect worker activity and resource availability."
    ),

    "retry_scheduled": (
        "firebase_retry_scheduled",
        "A temporary synchronization failure may have occurred.",
        "Review retry evidence and preserve the existing retry policy."
    ),

    "persistent_retry_records": (
        "firebase_persistent_retry",
        "Persistent records are awaiting synchronization retry.",
        "Review retry deadlines and connectivity conditions."
    ),

    "pending_backlog": (
        "firebase_pending_backlog",
        "Pending records exceeded the configured age threshold.",
        "Inspect worker activity and pending queue statistics."
    ),

    "queue_measurement_unavailable": (
        "firebase_queue_measurement",
        "Persistent queue monitoring evidence is unavailable.",
        "Verify read-only queue monitoring and database availability."
    ),

    "cloud_unverified": (
        "firebase_connectivity_unverified",
        "Recent successful cloud synchronization evidence is unavailable.",
        "Continue monitoring without assuming cloud connectivity."
    ),

    "heartbeat_unavailable": (
        "firebase_heartbeat_unavailable",
        "Worker heartbeat evidence is unavailable.",
        "Verify worker health reporting."
    ),

    "worker_not_started": (
        "firebase_worker_not_started",
        "Worker startup has not been observed.",
        "Verify managed worker startup and configuration."
    ),

    "worker_starting": (
        "firebase_worker_starting",
        "Worker startup is still being observed.",
        "Continue monitoring worker startup."
    ),

    "unrecognized_worker_state": (
        "firebase_unknown_worker_state",
        "Worker lifecycle evidence is not recognized.",
        "Inspect worker health reporting."
    ),

    "measurement_failed": (
        "firebase_measurement_failed",
        "Runtime health measurement could not be completed.",
        "Verify local health monitoring without initiating cloud writes."
    )
}


ERROR_RULES = {

    "CLOUD_PAYLOAD_VALIDATION_FAILED": (
        "firebase_payload_privacy_violation",
        "A synthetic cloud export failed privacy validation.",
        "Keep synchronization paused and request administrator "
        "review of payload validation and queue integrity."
    ),

    "HTTP_401": (
        "firebase_authentication_failure",
        "Credential or authentication failure may have occurred.",
        "Request administrator review of credential configuration."
    ),

    "HTTP_403": (
        "firebase_permission_failure",
        "Firebase IAM permissions or access configuration may be incorrect.",
        "Review authorized service account permissions without broadening access."
    ),

    "NETWORK_UNAVAILABLE": (
        "firebase_network_failure",
        "Network connectivity or request timeout may have occurred.",
        "Review connectivity and preserve scheduled retries."
    ),

    "HTTP_408": (
        "firebase_request_timeout",
        "A cloud request may have exceeded its timeout.",
        "Review network conditions and existing retry scheduling."
    ),

    "HTTP_429": (
        "firebase_rate_limit",
        "Cloud request rate or quota limits may have been reached.",
        "Review quota conditions and preserve retry backoff."
    ),

    "CLOUD_DOCUMENT_CONFLICT": (
        "firebase_document_conflict",
        "Existing cloud document differs from the expected result.",
        "Preserve both records and investigate without overwriting."
    ),

    "DATABASE_PROTECTION_FAILED": (
        "firebase_database_protection",
        "Required database security protections may be unavailable.",
        "Request administrator review of database protections."
    ),

    "FAILURE_PERSISTENCE_FAILED": (
        "firebase_failure_persistence",
        "Synchronization failure could not be reliably persisted.",
        "Keep synchronization paused and investigate before restart."
    ),

    "WORKER_START_FAILED": (
        "firebase_worker_start_failure",
        "Managed synchronization worker could not start.",
        "Inspect startup evidence without automatically restarting."
    ),

    "WORKER_RUNTIME_FAILED": (
        "firebase_worker_runtime_failure",
        "Managed synchronization worker reported a runtime failure.",
        "Inspect sanitized operational logs before recovery."
    ),

    "UNEXPECTED_WORKER_STOP": (
        "firebase_unexpected_worker_stop",
        "Synchronization worker stopped unexpectedly.",
        "Request administrator review of worker lifecycle."
    ),

    "SYNC_WORKER_ALREADY_RUNNING": (
        "firebase_worker_lock_conflict",
        "Another synchronization worker may hold the worker lock.",
        "Inspect running workers without removing active locks."
    )
}


SECURITY_ERROR_RULES = {'DATABASE_PROTECTION_CHECK_FAILED': ('firebase_database_protection',
                                      'Required database security protections could '
                                      'not be verified.',
                                      'Keep synchronization paused and request '
                                      'administrator review of database protections '
                                      'without modifying voting records.'),
 'DEMO_MODE_REQUIRED': ('firebase_unsafe_configuration',
                        'Required synthetic-only synchronization protection is '
                        'unavailable.',
                        'Keep synchronization inactive and review synthetic-only '
                        'restrictions.'),
 'INVALID_PENDING_RETRY_STATE': ('firebase_invalid_retry_metadata',
                                 'Pending synchronization retry metadata is '
                                 'inconsistent.',
                                 'Inspect retry metadata without resetting queue '
                                 'records.'),
 'INVALID_QUEUE_STATUS': ('firebase_invalid_queue_status',
                          'An unexpected persistent queue status was detected.',
                          'Request administrator review of queue integrity.'),
 'INVALID_SYNCED_QUEUE_STATE': ('firebase_invalid_synced_queue_state',
                                'Synchronized queue metadata is inconsistent.',
                                'Request administrator review of queue integrity '
                                'without resetting, deleting or replaying records.'),
 'PERSISTENT_PAUSE_CHECK_FAILED': ('firebase_persistent_pause',
                                   'Persistent synchronization safety conditions could '
                                   'not be verified.',
                                   'Preserve the synchronization pause and request '
                                   'administrator review of local safety evidence.'),
 'PERSISTENT_SYNC_PAUSE': ('firebase_persistent_pause',
                           'Persistent synchronization protection requires '
                           'intervention.',
                           'Preserve the synchronization pause and request '
                           'administrator review.'),
 'QUEUE_AUTHORIZATION_REJECTED': ('firebase_authorization_rejected',
                                  'Required synthetic export authorization could not '
                                  'be validated.',
                                  'Keep synchronization paused and review election '
                                  'authorization and administrator privileges without '
                                  'bypassing restrictions.'),
 'RECORD_EXECUTION_ALREADY_ACTIVE': ('firebase_execution_ownership_failure',
                                     'Synchronization execution ownership could not be '
                                     'established.',
                                     'Preserve the synchronization pause and request '
                                     'administrator review of worker and record '
                                     'ownership. Do not remove active locks.'),
 'RECORD_EXECUTION_OWNERSHIP_REQUIRED': ('firebase_execution_ownership_failure',
                                         'Synchronization execution ownership could '
                                         'not be established.',
                                         'Preserve the synchronization pause and '
                                         'request administrator review of worker and '
                                         'record ownership. Do not remove active '
                                         'locks.'),
 'SYNC_COMMITTED_STATE_UNCONFIRMED': ('firebase_committed_state_unconfirmed',
                                      'The committed synchronization queue state could '
                                      'not be verified.',
                                      'Preserve failure evidence and request '
                                      'administrator review of durable queue state. Do '
                                      'not replay or reset records.'),
 'SYNC_FAILURE_LATCH_CLEARANCE_FAILED': ('firebase_failure_marker_storage',
                                         'Persistent synchronization safety evidence '
                                         'could not be managed or inspected reliably.',
                                         'Keep synchronization paused and inspect '
                                         'storage availability and permissions. '
                                         'Preserve all existing failure evidence.'),
 'SYNC_FAILURE_LATCH_CREATION_FAILED': ('firebase_failure_marker_storage',
                                        'Persistent synchronization safety evidence '
                                        'could not be managed or inspected reliably.',
                                        'Keep synchronization paused and inspect '
                                        'storage availability and permissions. '
                                        'Preserve all existing failure evidence.'),
 'SYNC_FAILURE_LATCH_OWNERSHIP_INVALID': ('firebase_failure_marker_ownership',
                                          'Synchronization safety marker ownership '
                                          'could not be verified.',
                                          'Preserve existing failure evidence and '
                                          'request administrator review. Do not clear '
                                          'or replace the safety marker.'),
 'SYNC_FAILURE_LATCH_OWNERSHIP_REQUIRED': ('firebase_failure_marker_ownership',
                                           'Synchronization safety marker ownership '
                                           'could not be verified.',
                                           'Preserve existing failure evidence and '
                                           'request administrator review. Do not clear '
                                           'or replace the safety marker.'),
 'SYNC_FAILURE_LATCH_UNAVAILABLE': ('firebase_failure_marker_storage',
                                    'Persistent synchronization safety evidence could '
                                    'not be managed or inspected reliably.',
                                    'Keep synchronization paused and inspect storage '
                                    'availability and permissions. Preserve all '
                                    'existing failure evidence.'),
 'UNRESOLVED_BLOCKED_QUEUE_RECORD': ('firebase_persistent_block',
                                     'Unresolved blocked synchronization records '
                                     'exist.',
                                     'Investigate the persistent block before '
                                     'authorized recovery.'),
 'UNRESOLVED_FAILED_QUEUE_RECORD': ('firebase_persistent_failure',
                                    'Unresolved permanent synchronization failures '
                                    'exist.',
                                    'Investigate failed records without deleting or '
                                    'replaying them.'),
 'UNRESOLVED_SYNC_FAILURE_LATCH': ('firebase_unresolved_failure_marker',
                                   'A synchronization safety marker exists and may '
                                   'belong to an active operation or an unresolved '
                                   'interruption.',
                                   'Verify worker activity and preserve the safety '
                                   'marker. Request administrator review before '
                                   'considering recovery.'),
 'WORKER_LOCK_OR_EXECUTION_FAILED': ('firebase_execution_ownership_failure',
                                     'Synchronization execution ownership could not be '
                                     'established.',
                                     'Preserve the synchronization pause and request '
                                     'administrator review of worker and record '
                                     'ownership. Do not remove active locks.'),
 'WORKER_LOCK_OWNERSHIP_REQUIRED': ('firebase_execution_ownership_failure',
                                    'Synchronization execution ownership could not be '
                                    'established.',
                                    'Preserve the synchronization pause and request '
                                    'administrator review of worker and record '
                                    'ownership. Do not remove active locks.')}


def diagnose_firebase_sync(measurement):

    status = measurement.get("status", "unknown")

    reason = measurement.get("reason")

    if status == "healthy":

        return None

    if (
        status == "unknown"
        and measurement.get("enabled") is False
        and reason == "disabled"
    ):

        return None

    if status not in PRIORITIES:

        status = "unknown"

    error_code = sanitize_error_code(
        measurement.get("error_code")
    )

    safe_reason = (
        reason
        if isinstance(reason, str)
        and reason in REASON_RULES
        else "unclassified_condition"
    )

    rule = REASON_RULES.get(
        safe_reason,
        (
            "firebase_unclassified_condition",
            "Operational evidence requires further investigation.",
            "Verify Firebase health evidence and sanitized logs."
        )
    )

    # Error-specific diagnosis is permitted only for
    # corresponding runtime failure or retry conditions.

    if safe_reason in (
        "worker_failure",
        "record_failure",
        "retry_scheduled"
    ):

        if error_code in ERROR_RULES:

            rule = ERROR_RULES[error_code]

        elif (
            isinstance(error_code, str)
            and error_code.startswith("HTTP_")
            and error_code[5:].isdigit()
            and 500 <= int(error_code[5:]) <= 599
        ):

            rule = (
                "firebase_cloud_service_failure",
                "A temporary cloud service failure may have occurred.",
                "Review service availability and preserve retry backoff."
            )

    if (
        status == "critical"
        and safe_reason in (
            "worker_failure",
            "record_failure",
            "persistent_pause_required",
            "persistent_blocked_records",
            "persistent_failed_records",
            "invalid_queue_status",
            "invalid_retry_metadata",
            "database_protection_failed",
            "unsafe_configuration"
        )
        and error_code in SECURITY_ERROR_RULES
    ):

        rule = SECURITY_ERROR_RULES[error_code]

    category, possible_cause, action = rule

    evidence = {
        "status": status,
        "reason": safe_reason,
        "error_code": error_code
    }

    worker_status = measurement.get("worker_status")

    if worker_status in (
        "NOT_STARTED", "STARTING", "RUNNING",
        "IDLE", "CYCLE_COMPLETED", "BLOCKED",
        "FAILED", "REJECTED", "DISABLED", "STOPPED"
    ):

        evidence["worker_status"] = worker_status

    connectivity = measurement.get("cloud_connectivity")

    if connectivity in ("unverified", "recent_success"):

        evidence["cloud_connectivity"] = connectivity

    marker = measurement.get("persistent_marker")

    if isinstance(marker, dict):

        marker_status = marker.get("status")

        if marker_status in (
            "absent", "present", "unavailable"
        ):

            evidence["persistent_marker_status"] = marker_status

        if type(marker.get("pause_required")) is bool:

            evidence["persistent_marker_pause_required"] = (
                marker["pause_required"]
            )

        marker_error = sanitize_error_code(
            marker.get("error_code")
        )

        if marker_error in (
            "UNRESOLVED_SYNC_FAILURE_LATCH",
            "SYNC_FAILURE_LATCH_UNAVAILABLE"
        ):

            evidence["persistent_marker_error_code"] = marker_error

    queue = measurement.get("queue")

    if isinstance(queue, dict):

        for key in (
            "total_count",
            "pending_count",
            "synced_count",
            "failed_count",
            "retry_count",
            "blocked_count",
            "invalid_retry_count",
            "invalid_status_count",
            "due_count"
        ):

            value = queue.get(key)

            if type(value) is int and value >= 0:

                evidence[key] = value

        if type(queue.get("pause_required")) is bool:

            evidence["pause_required"] = queue["pause_required"]

        protection = queue.get("database_protection")

        if protection in ("verified", "failed", "unverified"):

            evidence["database_protection"] = protection

    return {
        "component": "firebase_sync",
        "severity": status,
        "priority": PRIORITIES[status],
        "category": category,
        "evidence": evidence,
        "possible_causes": [possible_cause],
        "root_cause_verified": False,
        "recommended_action": action,
        "automatic_execution_allowed": False
    }
