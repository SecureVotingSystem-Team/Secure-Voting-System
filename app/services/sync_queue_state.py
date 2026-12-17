import re

from datetime import datetime

from app.extensions import db

from app.models import DigitalResultQueue

from app.services.sync_retry_policy import (
    calculate_next_retry_at,
    validate_retryable_error_code
)

from app.services.sync_database_guard import (
    verify_sync_database_protection
)


ERROR_CODE_PATTERN = re.compile(
    r"[A-Z][A-Z0-9_]{0,79}"
)

MAX_RETRY_COUNT = 2147483647


def validate_error_code(error_code):

    if (
        not isinstance(error_code, str)
        or not ERROR_CODE_PATTERN.fullmatch(error_code)
    ):

        raise ValueError("INVALID_SYNC_ERROR_CODE")

    return error_code


def require_transition_eligible(record):

    from app.services.sync_pause_guard import (
        validate_queue_metadata
    )

    if record.status != "pending":

        raise PermissionError("QUEUE_NOT_PENDING")

    reason = validate_queue_metadata(record)

    if reason is not None:

        raise PermissionError(reason)

    return record


def get_pending_record(queue_id):

    if type(queue_id) is not int or queue_id <= 0:

        raise ValueError("INVALID_QUEUE_ID")

    verify_sync_database_protection()

    record = db.session.get(
        DigitalResultQueue,
        queue_id,
        populate_existing=True
    )

    if record is None:

        raise ValueError("QUEUE_RECORD_NOT_FOUND")

    return require_transition_eligible(record)


def validate_pending_transition(record, values):

    from app.services.sync_retry_policy import (
        RETRYABLE_ERROR_CODES
    )

    from app.services.sync_pause_guard import (
        valid_queue_timestamp
    )

    require_transition_eligible(record)

    if type(values) is not dict:

        raise ValueError("INVALID_QUEUE_UPDATE_VALUES")

    common_fields = {
        "status",
        "synced_at",
        "next_retry_at",
        "last_error"
    }

    status = values.get("status")

    if status not in ("pending", "synced", "failed"):

        raise ValueError("INVALID_QUEUE_DESTINATION_STATUS")

    retry_transition = (
        status == "pending"
        and isinstance(values.get("last_error"), str)
        and values["last_error"] in RETRYABLE_ERROR_CODES
    )

    expected_fields = (
        common_fields | {"retry_count"}
        if retry_transition
        else common_fields
    )

    if set(values) != expected_fields:

        raise ValueError("INVALID_QUEUE_UPDATE_FIELDS")

    if status == "synced":

        if (
            not valid_queue_timestamp(values["synced_at"])
            or values["synced_at"] > datetime.now()
            or values["next_retry_at"] is not None
            or values["last_error"] is not None
        ):

            raise ValueError("INVALID_SYNCED_DESTINATION")

        return True

    if values["synced_at"] is not None:

        raise ValueError("INVALID_UNSYNCED_DESTINATION")

    error_code = validate_error_code(
        values["last_error"]
    )

    if retry_transition:

        expected_count = min(
            record.retry_count + 1,
            MAX_RETRY_COUNT
        )

        if (
            type(values["retry_count"]) is not int
            or values["retry_count"] != expected_count
        ):

            raise ValueError("INVALID_RETRY_COUNT_TRANSITION")

        deadline = values["next_retry_at"]

        if (
            not valid_queue_timestamp(deadline)
            or deadline <= datetime.now()
            or deadline > calculate_next_retry_at(expected_count)
        ):

            raise ValueError("INVALID_RETRY_DEADLINE_TRANSITION")

        return True

    if error_code in RETRYABLE_ERROR_CODES:

        raise ValueError("INVALID_TERMINAL_ERROR_CLASSIFICATION")

    if values["next_retry_at"] is not None:

        raise ValueError("INVALID_BLOCKED_OR_FAILED_DEADLINE")

    return True


def require_queue_mutation_lock(queue_id):

    from app.services.sync_worker_lock import (
        get_current_execution_lock,
        get_current_record_owner
    )

    try:

        execution_lock = get_current_execution_lock()

    except Exception:

        execution_lock = None

    if execution_lock is None:

        raise PermissionError(
            "WORKER_LOCK_OWNERSHIP_REQUIRED"
        )

    if type(queue_id) is not int or queue_id <= 0:

        raise PermissionError(
            "INVALID_QUEUE_ID"
        )

    try:

        record_owner = get_current_record_owner(queue_id)

    except Exception:

        record_owner = None

    if record_owner is None:

        raise PermissionError(
            "RECORD_EXECUTION_OWNERSHIP_REQUIRED"
        )

    return record_owner


def apply_pending_update(record, values):

    require_queue_mutation_lock(record.id)

    verify_sync_database_protection()

    validate_pending_transition(record, values)

    updated = DigitalResultQueue.query.filter_by(
        id=record.id,
        status="pending",
        retry_count=record.retry_count,
        next_retry_at=record.next_retry_at,
        last_error=record.last_error,
        synced_at=record.synced_at
    ).update(
        values,
        synchronize_session=False
    )

    if updated != 1:

        raise RuntimeError(
            "QUEUE_STATE_CHANGED"
        )

    db.session.commit()


def mark_queue_synced(queue_id):

    require_queue_mutation_lock(queue_id)

    try:

        record = get_pending_record(queue_id)

        apply_pending_update(record, {
            "status": "synced",
            "synced_at": datetime.now(),
            "next_retry_at": None,
            "last_error": None
        })

        return "SYNCED"

    except Exception:

        db.session.rollback()
        raise


def schedule_queue_retry(queue_id, error_code):

    require_queue_mutation_lock(queue_id)

    try:

        error_code = validate_error_code(
            error_code
        )

        error_code = validate_retryable_error_code(
            error_code
        )

        record = get_pending_record(queue_id)

        retry_count = min(
            record.retry_count + 1,
            MAX_RETRY_COUNT
        )

        next_retry_at = calculate_next_retry_at(
            retry_count
        )

        apply_pending_update(record, {
            "status": "pending",
            "retry_count": retry_count,
            "next_retry_at": next_retry_at,
            "last_error": error_code,
            "synced_at": None
        })

        return {
            "status": "RETRY_SCHEDULED",
            "retry_count": retry_count,
            "next_retry_at": next_retry_at
        }

    except Exception:

        db.session.rollback()
        raise


def mark_queue_blocked(queue_id, error_code):

    require_queue_mutation_lock(queue_id)

    from app.services.sync_retry_policy import (
        RETRYABLE_ERROR_CODES
    )

    try:

        error_code = validate_error_code(
            error_code
        )

        if error_code in RETRYABLE_ERROR_CODES:

            raise ValueError(
                "RETRYABLE_ERROR_CANNOT_BLOCK_QUEUE"
            )

        record = get_pending_record(queue_id)

        apply_pending_update(record, {
            "status": "pending",
            "next_retry_at": None,
            "last_error": error_code,
            "synced_at": None
        })

        return "BLOCKED"

    except Exception:

        db.session.rollback()
        raise


def mark_queue_failed(queue_id, error_code):

    require_queue_mutation_lock(queue_id)

    try:

        error_code = validate_error_code(
            error_code
        )

        record = get_pending_record(queue_id)

        apply_pending_update(record, {
            "status": "failed",
            "next_retry_at": None,
            "last_error": error_code,
            "synced_at": None
        })

        return "FAILED"

    except Exception:

        db.session.rollback()
        raise
