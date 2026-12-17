from datetime import datetime, timezone

from sqlalchemy import or_

from app.extensions import db
from app.models import VoteSyncQueue

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.fictional_evm_receipt import (
    upload_evm_receipt
)

from app.services.evm_sync_retry import (
    classify_evm_retry,
    calculate_retry_time
)


def synchronize_pending_evm_receipts(limit=10):

    require_standalone_export_environment()

    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("INVALID_BATCH_LIMIT")

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    records = VoteSyncQueue.query.filter(
        VoteSyncQueue.status == "pending",
        or_(
            VoteSyncQueue.next_retry_at.is_(None),
            VoteSyncQueue.next_retry_at <= now
        )
    ).order_by(
        VoteSyncQueue.id.asc()
    ).limit(limit).all()

    record_ids = [record.id for record in records]

    synced = 0
    retried = 0
    failed = 0

    for record_id in record_ids:

        try:

            require_standalone_export_environment()

            record = db.session.get(
                VoteSyncQueue, record_id
            )

            if record is None or record.status != "pending":
                continue

            result = upload_evm_receipt(record_id)

            if result["status"] not in {
                "CREATED", "ALREADY_EXISTS"
            }:
                raise RuntimeError("UPLOAD_NOT_VERIFIED")

            if result["document_id"] != record.serial_number:
                raise RuntimeError("SERIAL_MISMATCH")

            record.status = "synced"

            record.synced_at = datetime.now(
                timezone.utc
            ).replace(tzinfo=None)

            record.next_retry_at = None
            record.last_error = None

            db.session.commit()

            synced += 1

        except Exception as error:

            db.session.rollback()

            retry_code = classify_evm_retry(error)

            if retry_code is None:

                from app.services.digital_result_backup import (
                    DigitalResultSyncError
                )

                if not isinstance(error, DigitalResultSyncError):
                    raise

                if error.blocked or error.retryable:
                    raise

                if error.code not in {"HTTP_400", "HTTP_404"}:
                    raise

                require_standalone_export_environment()

                record = db.session.get(
                    VoteSyncQueue, record_id
                )

                if record is None or record.status != "pending":
                    raise RuntimeError("INVALID_FAILURE_RECORD")

                record.status = "failed"
                record.last_error = error.code
                record.next_retry_at = None
                record.synced_at = None

                db.session.commit()

                failed += 1
                continue

            require_standalone_export_environment()

            record = db.session.get(
                VoteSyncQueue, record_id
            )

            if record is None or record.status != "pending":
                raise RuntimeError("INVALID_RETRY_RECORD")

            record.retry_count += 1

            record.next_retry_at = calculate_retry_time(
                record.retry_count
            )

            record.last_error = retry_code

            db.session.commit()

            retried += 1

    return {
        "processed": len(record_ids),
        "synced": synced,
        "retried": retried,
        "failed": failed
    }
