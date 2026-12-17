from datetime import datetime

from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.synthetic_live_transport import (
    upload_synthetic_record,
    resolve_export_payload
)

from app.services.digital_result_backup import (
    DigitalResultSyncError
)

from app.services.sync_retry_policy import (
    RETRYABLE_ERROR_CODES,
    calculate_next_retry_at
)


MAX_RETRY_COUNT = 2147483647

SUCCESS_CODES = frozenset({
    "CREATED",
    "ALREADY_EXISTS"
})


def process_live_synthetic_record(record_id):

    try:

        require_standalone_export_environment()

        expected = resolve_export_payload(record_id)

        db.session.rollback()

        retry_error = None

        try:

            result = upload_synthetic_record(
                record_id
            )

        except DigitalResultSyncError as error:

            if error.blocked:
                raise

            if (
                not error.retryable
                or error.code not in RETRYABLE_ERROR_CODES
            ):
                raise

            retry_error = error.code
            result = None

        db.session.rollback()

        require_standalone_export_environment()

        fresh = resolve_export_payload(record_id)

        if fresh != expected:

            raise PermissionError(
                "EXPORT_PAYLOAD_CHANGED"
            )

        record = db.session.get(
            SyntheticResultOutbox,
            record_id,
            populate_existing=True
        )

        if result in SUCCESS_CODES:

            record.status = "synced"
            record.synced_at = datetime.now()
            record.last_error = None
            record.next_retry_at = None

        elif retry_error is not None:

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

                record.last_error = retry_error
                record.synced_at = None

        else:

            raise RuntimeError(
                "UNVERIFIED_TRANSMISSION_RESULT"
            )

        db.session.flush()

        expected_status = record.status
        expected_retry_count = record.retry_count
        expected_error = record.last_error

        db.session.commit()

        db.session.expire_all()

        persisted = db.session.get(
            SyntheticResultOutbox,
            record_id,
            populate_existing=True
        )

        if (
            persisted is None
            or persisted.status != expected_status
            or persisted.retry_count != expected_retry_count
            or persisted.last_error != expected_error
        ):

            raise RuntimeError(
                "PERSISTED_STATE_VERIFICATION_FAILED"
            )

        db.session.rollback()

        return expected_status

    except Exception:

        db.session.rollback()

        raise
