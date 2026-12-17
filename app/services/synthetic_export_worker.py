from datetime import datetime

from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.synthetic_export_guard import (
    require_standalone_export_environment,
    LOCK_PATH
)

from app.services.synthetic_export_authorization import (
    require_synthetic_export_authorization
)

from app.services.synthetic_live_processor import (
    process_live_synthetic_record
)

from app.services.sync_worker_lock import (
    SyncWorkerLock
)


def get_due_export_ids(limit=1):

    require_standalone_export_environment()

    if type(limit) is not int or not 1 <= limit <= 10:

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


def run_synthetic_export_cycle(app, limit=1):

    require_synthetic_export_authorization()

    if type(limit) is not int or not 1 <= limit <= 10:

        raise ValueError("INVALID_BATCH_SIZE")

    summary = {
        "selected": 0,
        "processed": 0,
        "synced": 0,
        "pending": 0,
        "failed": 0
    }

    with SyncWorkerLock(LOCK_PATH):

        with app.app_context():

            try:

                require_standalone_export_environment()

                record_ids = get_due_export_ids(limit)

                summary["selected"] = len(record_ids)

                db.session.rollback()

                for record_id in record_ids:

                    require_standalone_export_environment()

                    status = process_live_synthetic_record(
                        record_id
                    )

                    if status not in {
                        "synced", "pending", "failed"
                    }:

                        raise RuntimeError(
                            "UNEXPECTED_PROCESSOR_STATUS"
                        )

                    summary["processed"] += 1
                    summary[status] += 1

                    db.session.remove()

                    if status == "failed":
                        break

                return summary

            except Exception:

                db.session.rollback()

                raise

            finally:

                db.session.remove()
