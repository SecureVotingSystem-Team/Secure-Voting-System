"""Read-only Firebase operational health evaluation."""

import os

from app.services.firebase_runtime_health import (
    read_firebase_runtime_health,
    sanitize_error_code
)


IDLE_HEARTBEAT_LIMIT = 45
RUNNING_HEARTBEAT_LIMIT = 600
SUCCESS_EVIDENCE_LIMIT = 300


def evaluate_firebase_health(
    evidence,
    sync_enabled,
    demo_only
):

    worker_status = evidence.get("worker_status", "NOT_STARTED")
    worker_age = evidence.get("worker_age_seconds")
    success_age = evidence.get("success_age_seconds")

    worker_error = sanitize_error_code(
        evidence.get("worker_error_code")
    )

    record_status = evidence.get("last_record_status")

    record_error = sanitize_error_code(
        evidence.get("last_record_error_code")
    )

    result = {
        "status": "unknown",
        "enabled": sync_enabled,
        "demo_only": demo_only,
        "worker_status": worker_status,
        "worker_age_seconds": worker_age,
        "last_record_status": record_status,
        "last_success_at": evidence.get("last_success_at"),
        "success_age_seconds": success_age,
        "cloud_connectivity": "unverified",
        "error_code": None,
        "reason": None,
        "message": ""
    }

    def finish(status, reason, message, error_code=None):

        result.update({
            "status": status,
            "reason": reason,
            "message": message,
            "error_code": error_code
        })

        return result

    if not sync_enabled:

        return finish(
            "unknown",
            "disabled",
            "Firebase synchronization is intentionally disabled."
        )

    if not demo_only:

        return finish(
            "critical",
            "unsafe_configuration",
            "Firebase synchronization requires synthetic-only mode.",
            "DEMO_MODE_REQUIRED"
        )

    if worker_status in ("BLOCKED", "FAILED", "REJECTED"):

        return finish(
            "critical",
            "worker_failure",
            "Firebase synchronization worker is blocked or failed.",
            worker_error
        )

    if worker_status in ("STOPPED", "DISABLED"):

        return finish(
            "critical",
            "worker_unavailable",
            "Firebase is enabled but its worker is unavailable.",
            worker_error
        )

    if record_status in ("BLOCKED", "FAILED", "REJECTED"):

        return finish(
            "critical",
            "record_failure",
            "An unresolved synchronization failure requires review.",
            record_error
        )

    if worker_status == "NOT_STARTED":

        return finish(
            "unknown",
            "worker_not_started",
            "Firebase worker startup has not been observed."
        )

    heartbeat_limit = (
        RUNNING_HEARTBEAT_LIMIT
        if worker_status == "RUNNING"
        else IDLE_HEARTBEAT_LIMIT
    )

    if worker_age is None:

        return finish(
            "unknown",
            "heartbeat_unavailable",
            "Firebase worker heartbeat is unavailable."
        )

    if worker_age > heartbeat_limit:

        return finish(
            "warning",
            "stale_heartbeat",
            "Firebase worker heartbeat is outdated."
        )

    if worker_status == "STARTING":

        return finish(
            "unknown",
            "worker_starting",
            "Firebase synchronization worker is starting."
        )

    if worker_status not in (
        "RUNNING",
        "IDLE",
        "CYCLE_COMPLETED"
    ):

        return finish(
            "unknown",
            "unrecognized_worker_state",
            "Firebase worker state could not be evaluated."
        )

    if record_status == "RETRY_SCHEDULED":

        return finish(
            "warning",
            "retry_scheduled",
            "Firebase synchronization encountered a retryable failure.",
            record_error
        )

    if (
        record_status == "SYNCED"
        and success_age is not None
        and 0 <= success_age <= SUCCESS_EVIDENCE_LIMIT
        and evidence.get("last_cloud_result") in (
            "CREATED",
            "ALREADY_EXISTS"
        )
    ):

        result["cloud_connectivity"] = "recent_success"

        return finish(
            "healthy",
            "recent_sync_success",
            "Recent successful Firebase synchronization was observed."
        )

    return finish(
        "unknown",
        "cloud_unverified",
        "Firebase worker is active but current cloud connectivity is unverified."
    )


PENDING_BACKLOG_LIMIT = 300


def combine_firebase_health(runtime, queue):

    result = dict(runtime)

    result["queue"] = dict(queue)

    marker = read_persistent_marker_health()

    result["persistent_marker"] = marker


    def finish(status, reason, message, error_code=None):

        result.update({
            "status": status,
            "reason": reason,
            "message": message,
            "error_code": error_code
        })

        return result

    # Intentional disabling must not generate active alerts.
    # Persistent evidence remains visible in queue metadata.

    if not runtime.get("enabled"):

        return result

    if runtime.get("status") == "critical":

        return result

    if marker["pause_required"]:

        return finish(
            "critical",
            "persistent_pause_required",
            "Persistent synchronization safety evidence requires review.",
            marker["error_code"]
        )


    if queue.get("database_protection") == "failed":

        return finish(
            "critical",
            "database_protection_failed",
            "Firebase queue database protection failed.",
            "DATABASE_PROTECTION_FAILED"
        )

    if not queue.get("available"):

        return finish(
            "warning",
            "queue_measurement_unavailable",
            "Persistent Firebase queue health could not be verified.",
            "QUEUE_HEALTH_MEASUREMENT_FAILED"
        )

    if queue.get("failed_count", 0) > 0:

        return finish(
            "critical",
            "persistent_failed_records",
            "Unresolved failed synchronization records require review.",
            "UNRESOLVED_FAILED_QUEUE_RECORD"
        )

    if queue.get("blocked_count", 0) > 0:

        return finish(
            "critical",
            "persistent_blocked_records",
            "Unresolved blocked synchronization records require review.",
            "UNRESOLVED_BLOCKED_QUEUE_RECORD"
        )

    if queue.get("invalid_retry_count", 0) > 0:

        return finish(
            "critical",
            "invalid_retry_metadata",
            "Persistent synchronization retry metadata is inconsistent.",
            "INVALID_PENDING_RETRY_STATE"
        )

    if queue.get("invalid_status_count", 0) > 0:

        return finish(
            "critical",
            "invalid_queue_status",
            "Unexpected synchronization queue status detected.",
            "INVALID_QUEUE_STATUS"
        )

    if queue.get("pause_required"):

        return finish(
            "critical",
            "persistent_pause_required",
            "Persistent synchronization protection requires review.",
            "PERSISTENT_SYNC_PAUSE"
        )

    if runtime.get("status") == "warning":

        return result

    if queue.get("retry_count", 0) > 0:

        return finish(
            "warning",
            "persistent_retry_records",
            "Synchronization records are awaiting retry."
        )

    pending_age = queue.get("oldest_pending_age_seconds")

    if (
        queue.get("pending_count", 0) > 0
        and pending_age is not None
        and pending_age > PENDING_BACKLOG_LIMIT
    ):

        return finish(
            "warning",
            "pending_backlog",
            "Pending synchronization records exceed the age threshold."
        )

    return result



def read_persistent_marker_health():
    """Inspect durable safety evidence without changing it."""

    try:
        from app.services.sync_failure_latch import (
            get_failure_latch_reason
        )

        reason = get_failure_latch_reason()

    except Exception:
        reason = "SYNC_FAILURE_LATCH_UNAVAILABLE"

    if reason is None:
        return {
            "status": "absent",
            "error_code": None,
            "pause_required": False
        }

    if reason == "UNRESOLVED_SYNC_FAILURE_LATCH":
        return {
            "status": "present",
            "error_code": reason,
            "pause_required": True
        }

    return {
        "status": "unavailable",
        "error_code": "SYNC_FAILURE_LATCH_UNAVAILABLE",
        "pause_required": True
    }


def check_combined_firebase_health():

    runtime = check_firebase_health()

    try:

        from app.tools.firebase_queue_health import (
            read_firebase_queue_health
        )

        queue = read_firebase_queue_health()

        return combine_firebase_health(runtime, queue)

    except Exception:

        return combine_firebase_health(
            runtime,
            {
                "available": False,
                "database_protection": "unverified",
                "error_code": "QUEUE_HEALTH_MEASUREMENT_FAILED"
            }
        )


def check_firebase_health():

    sync_enabled = os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() == "true"

    demo_only = os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() == "true"

    try:

        return evaluate_firebase_health(
            read_firebase_runtime_health(),
            sync_enabled,
            demo_only
        )

    except Exception:

        return {
            "status": "unknown",
            "enabled": sync_enabled,
            "demo_only": demo_only,
            "cloud_connectivity": "unverified",
            "reason": "measurement_failed",
            "message": "Firebase health measurement failed."
        }
