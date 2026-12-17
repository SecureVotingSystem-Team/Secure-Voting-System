import re
from pathlib import Path

from datetime import datetime

from app.extensions import db

from app.models import SyntheticResultOutbox

from app.services.synthetic_outbox_service import (
    require_synthetic_outbox_environment
)

from app.services.vote_sync_demo_payload import (
    validate_synthetic_payload
)

from app.services.sync_retry_policy import (
    RETRYABLE_ERROR_CODES,
    calculate_next_retry_at,
    is_retry_due
)

from app.services.sync_worker_lock import (
    require_execution_lock
)

from app.services.vote_sync_security import (
    PROJECT_ROOT
)


LOCK_PATH = (
    PROJECT_ROOT
    / "instance"
    / "vote_cloud_demo"
    / "synthetic_export_worker.lock"
)

MAX_RETRY_COUNT = 2147483647

SUCCESS_CODES = frozenset({
    "CREATED",
    "ALREADY_EXISTS"
})


def require_processor_environment():

    require_execution_lock(LOCK_PATH)

    require_synthetic_outbox_environment()

    return True


def get_due_synthetic_ids(limit=10):

    require_processor_environment()

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("INVALID_BATCH_SIZE")

    now = datetime.now()

    records = (
        SyntheticResultOutbox.query
        .filter(
            SyntheticResultOutbox.status == "pending"
        )
        .filter(
            db.or_(
                SyntheticResultOutbox.next_retry_at.is_(None),
                SyntheticResultOutbox.next_retry_at <= now
            )
        )
        .order_by(
            SyntheticResultOutbox.created_at,
            SyntheticResultOutbox.id
        )
        .limit(limit)
        .all()
    )

    return [record.id for record in records]


def get_pending_synthetic_record(record_id):

    require_processor_environment()

    if type(record_id) is not int or record_id <= 0:
        raise ValueError("INVALID_RECORD_ID")

    record = db.session.get(
        SyntheticResultOutbox,
        record_id,
        populate_existing=True
    )

    if record is None:
        raise ValueError("SYNTHETIC_RECORD_NOT_FOUND")

    if record.status != "pending":
        raise PermissionError("RECORD_NOT_PENDING")

    if not is_retry_due(record.next_retry_at):
        raise PermissionError("RETRY_NOT_DUE")

    return record


def resolve_synthetic_record(record_id):

    record = get_pending_synthetic_record(record_id)

    return validate_synthetic_payload({
        "serial_number": record.serial_number,
        "candidate_name": record.candidate_name
    })


def apply_simulated_result(record_id, result_code):

    permanent_database = (
        PROJECT_ROOT
        / "instance"
        / "vote_cloud_demo"
        / "fictional_voting.db"
    )

    configured_database = Path(
        db.engine.url.database
    ).resolve(strict=True)

    if configured_database.samefile(permanent_database):
        raise PermissionError(
            "SIMULATION_REQUIRES_TEST_DATABASE"
        )


    try:

        record = get_pending_synthetic_record(
            record_id
        )

        validate_synthetic_payload({
            "serial_number": record.serial_number,
            "candidate_name": record.candidate_name
        })

        if type(result_code) is not str:
            raise ValueError("INVALID_RESULT_CODE")

        if result_code in SUCCESS_CODES:

            record.status = "synced"
            record.synced_at = datetime.now()
            record.last_error = None
            record.next_retry_at = None

        elif result_code in RETRYABLE_ERROR_CODES:

            if record.retry_count >= MAX_RETRY_COUNT:

                record.status = "failed"
                record.last_error = "RETRY_LIMIT_REACHED"
                record.next_retry_at = None
                record.synced_at = None

            else:

                record.retry_count += 1

                record.next_retry_at = (
                    calculate_next_retry_at(
                        record.retry_count
                    )
                )

                record.last_error = result_code
                record.synced_at = None

        else:

            if not re.fullmatch(
                r"[A-Z][A-Z0-9_]{0,79}",
                result_code
            ):
                raise ValueError("INVALID_RESULT_CODE")

            record.status = "failed"
            record.last_error = result_code
            record.next_retry_at = None
            record.synced_at = None

        db.session.flush()

        return record.status

    except Exception:

        db.session.rollback()

        raise
