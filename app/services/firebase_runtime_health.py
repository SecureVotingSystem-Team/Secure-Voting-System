"""Thread-safe, process-local Firebase operational evidence."""

import threading
import time
from datetime import datetime, timezone


_LOCK = threading.Lock()

WORKER_STATES = frozenset({
    "NOT_STARTED",
    "STARTING",
    "RUNNING",
    "IDLE",
    "CYCLE_COMPLETED",
    "BLOCKED",
    "FAILED",
    "REJECTED",
    "DISABLED",
    "STOPPED"
})

RECORD_STATES = frozenset({
    "SYNCED",
    "RETRY_SCHEDULED",
    "BLOCKED",
    "FAILED",
    "REJECTED",
    "DEFERRED",
    "DISABLED"
})

ERROR_CODES = frozenset({
    "INVALID_QUEUE_STATUS",
    "INVALID_SYNCED_QUEUE_STATE",
    "RECORD_EXECUTION_ALREADY_ACTIVE",
    "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
    "SYNC_COMMITTED_STATE_UNCONFIRMED",
    "SYNC_FAILURE_LATCH_CLEARANCE_FAILED",
    "SYNC_FAILURE_LATCH_CREATION_FAILED",
    "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID",
    "SYNC_FAILURE_LATCH_OWNERSHIP_REQUIRED",
    "SYNC_FAILURE_LATCH_UNAVAILABLE",
    "UNRESOLVED_SYNC_FAILURE_LATCH",
    "WORKER_LOCK_OWNERSHIP_REQUIRED",
    "CLOUD_PAYLOAD_VALIDATION_FAILED",
    "NETWORK_UNAVAILABLE",
    "HTTP_401",
    "HTTP_403",
    "HTTP_408",
    "HTTP_429",
    "CLOUD_DOCUMENT_CONFLICT",
    "DATABASE_PROTECTION_FAILED",
    "DATABASE_PROTECTION_CHECK_FAILED",
    "PERSISTENT_PAUSE_CHECK_FAILED",
    "PERSISTENT_SYNC_PAUSE",
    "UNRESOLVED_FAILED_QUEUE_RECORD",
    "UNRESOLVED_BLOCKED_QUEUE_RECORD",
    "INVALID_PENDING_RETRY_STATE",
    "FAILURE_PERSISTENCE_FAILED",
    "WORKER_CYCLE_FAILED",
    "WORKER_LOCK_OR_EXECUTION_FAILED",
    "SYNC_WORKER_ALREADY_RUNNING",
    "DEMO_MODE_REQUIRED",
    "QUEUE_VALIDATION_FAILED",
    "QUEUE_AUTHORIZATION_REJECTED",
    "SYNC_PROCESSING_FAILED",
    "UNEXPECTED_UPLOAD_RESULT",
    "INVALID_QUEUE_ID",
    "WORKER_START_FAILED",
    "WORKER_RUNTIME_FAILED",
    "UNEXPECTED_WORKER_STOP"
} | {
    f"HTTP_{code}" for code in range(500, 600)
})


_STATE = {
    "worker_status": "NOT_STARTED",
    "worker_error_code": None,
    "worker_updated_at": None,
    "worker_updated_monotonic": None,
    "last_record_status": None,
    "last_record_error_code": None,
    "last_record_at": None,
    "last_success_at": None,
    "last_success_monotonic": None,
    "last_cloud_result": None
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sanitize_error_code(error_code):

    if error_code is None:
        return None

    if isinstance(error_code, str) and error_code in ERROR_CODES:
        return error_code

    return "UNCLASSIFIED_SYNC_ERROR"


def record_worker_health(status, error_code=None):

    if not isinstance(status, str) or status not in WORKER_STATES:
        raise ValueError("INVALID_WORKER_HEALTH_STATUS")

    with _LOCK:

        _STATE.update({
            "worker_status": status,
            "worker_error_code": sanitize_error_code(error_code),
            "worker_updated_at": utc_now(),
            "worker_updated_monotonic": time.monotonic()
        })


def record_sync_health(status, error_code=None, cloud_result=None):

    if not isinstance(status, str) or status not in RECORD_STATES:
        raise ValueError("INVALID_RECORD_HEALTH_STATUS")

    if status == "SYNCED" and cloud_result not in (
        "CREATED",
        "ALREADY_EXISTS"
    ):
        raise ValueError("INVALID_CLOUD_SUCCESS_EVIDENCE")

    with _LOCK:

        _STATE.update({
            "last_record_status": status,
            "last_record_error_code": sanitize_error_code(error_code),
            "last_record_at": utc_now()
        })

        if status == "SYNCED":

            _STATE.update({
                "last_success_at": utc_now(),
                "last_success_monotonic": time.monotonic(),
                "last_cloud_result": cloud_result
            })


def read_firebase_runtime_health():

    with _LOCK:

        snapshot = dict(_STATE)
        now = time.monotonic()

        for source_key, output_key in (
            ("worker_updated_monotonic", "worker_age_seconds"),
            ("last_success_monotonic", "success_age_seconds")
        ):

            value = snapshot.pop(source_key)

            snapshot[output_key] = (
                None
                if value is None
                else round(max(0, now - value), 2)
            )

        return snapshot
