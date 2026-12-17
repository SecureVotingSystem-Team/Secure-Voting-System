from datetime import datetime

from app.models import DigitalResultQueue

from pathlib import Path

from app.services import sync_failure_latch


from app.services.sync_database_guard import (
    verify_sync_database_protection
)

from app.services.sync_queue_state import (
    MAX_RETRY_COUNT
)


from app.services.sync_retry_policy import (
    RETRYABLE_ERROR_CODES
)

VALID_QUEUE_STATUSES = frozenset(
    {"pending", "synced", "failed"}
)


def valid_queue_timestamp(value):

    return (
        isinstance(value, datetime)
        and value.tzinfo is None
    )


def validate_queue_metadata(record):

    if record.status not in VALID_QUEUE_STATUSES:

        return "INVALID_QUEUE_STATUS"

    if record.status == "failed":

        return "UNRESOLVED_FAILED_QUEUE_RECORD"

    if (
        type(record.retry_count) is not int
        or record.retry_count < 0
        or record.retry_count > MAX_RETRY_COUNT
    ):

        return "INVALID_PENDING_RETRY_STATE"

    if record.status == "synced":

        if (
            not valid_queue_timestamp(record.synced_at)
            or record.next_retry_at is not None
            or record.last_error is not None
        ):

            return "INVALID_SYNCED_QUEUE_STATE"

        return None

    if record.synced_at is not None:

        return "INVALID_PENDING_RETRY_STATE"

    if record.last_error is None:

        if (
            record.next_retry_at is not None
            or record.retry_count != 0
        ):

            return "INVALID_PENDING_RETRY_STATE"

        return None

    if (
        not isinstance(record.last_error, str)
        or record.last_error not in RETRYABLE_ERROR_CODES
    ):

        return "UNRESOLVED_BLOCKED_QUEUE_RECORD"

    if (
        not valid_queue_timestamp(record.next_retry_at)
        or record.retry_count < 1
    ):

        return "INVALID_PENDING_RETRY_STATE"

    return None


def get_marker_pause_reason(owner=None):

    try:

        reason = (
            sync_failure_latch.get_failure_latch_reason()
        )

        if owner is None:

            return reason

        if reason != "UNRESOLVED_SYNC_FAILURE_LATCH":

            return (
                reason
                or "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID"
            )

        if not sync_failure_latch.verify_owned_failure_latch(
            owner
        ):

            return "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID"

        expected_path = Path(
            sync_failure_latch.DEFAULT_LATCH_PATH
        ).absolute()

        if owner.path != expected_path:

            return "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID"

        return None

    except Exception:

        return "SYNC_FAILURE_LATCH_UNAVAILABLE"


def get_persistent_pause_reason(owner=None):

    marker_reason = get_marker_pause_reason(owner)

    if marker_reason is not None:

        return marker_reason

    verify_sync_database_protection()

    records = (
        DigitalResultQueue.query
        .populate_existing()
        .all()
    )

    for record in records:

        if record.status == "failed":

            return "UNRESOLVED_FAILED_QUEUE_RECORD"

    for record in records:

        reason = validate_queue_metadata(record)

        if reason is not None:

            return reason

    return None
