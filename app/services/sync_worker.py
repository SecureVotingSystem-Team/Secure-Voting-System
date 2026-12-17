import os
import threading

from datetime import datetime

from sqlalchemy import or_

from app.extensions import db

from app.models import DigitalResultQueue

from app.services.sync_database_guard import (
    verify_sync_database_protection
)

from app.services.sync_record_processor import (
    process_sync_record
)


from app.services.sync_worker_lock import (
    SyncWorkerLock
)


from app.services.sync_pause_guard import (
    get_persistent_pause_reason
)


from app.services.firebase_runtime_health import (
    record_sync_health,
    record_worker_health
)


def publish_worker_health(status, error_code=None):

    try:

        record_worker_health(
            status=status,
            error_code=error_code
        )

    except Exception:
        # Monitoring must not interrupt synchronization.
        pass


def publish_record_health(result):

    try:

        record_sync_health(
            status=result.get("status"),
            error_code=result.get("error_code"),
            cloud_result=result.get("cloud_result")
        )

    except Exception:
        # Monitoring must never interrupt synchronization.
        pass


DEFAULT_POLL_INTERVAL = 10

DEFAULT_BATCH_SIZE = 10


def sync_enabled():

    return os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() == "true"


def demo_only_enabled():

    return os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() == "true"


def get_due_queue_ids(limit=DEFAULT_BATCH_SIZE):

    if type(limit) is not int or not 1 <= limit <= 100:

        raise ValueError("INVALID_BATCH_SIZE")

    verify_sync_database_protection()

    now = datetime.now()

    rows = db.session.query(
        DigitalResultQueue.id
    ).filter(
        DigitalResultQueue.status == "pending",
        or_(
            DigitalResultQueue.next_retry_at.is_(None),
            DigitalResultQueue.next_retry_at <= now
        )
    ).order_by(
        DigitalResultQueue.created_at,
        DigitalResultQueue.id
    ).limit(limit).all()

    return [row[0] for row in rows]


def _run_sync_cycle_unlocked(
    app,
    stop_event=None,
    batch_size=DEFAULT_BATCH_SIZE
):

    if not sync_enabled():

        return {
            "status": "DISABLED",
            "processed": 0,
            "pause_worker": True
        }

    if not demo_only_enabled():

        return {
            "status": "BLOCKED",
            "error_code": "DEMO_MODE_REQUIRED",
            "processed": 0,
            "pause_worker": True
        }

    processed = 0

    try:

        with app.app_context():

            try:

                pause_reason = get_persistent_pause_reason()

                if pause_reason is not None:

                    return {
                        "status": "BLOCKED",
                        "error_code": pause_reason,
                        "processed": 0,
                        "pause_worker": True
                    }

                queue_ids = get_due_queue_ids(
                    batch_size
                )

            finally:

                db.session.remove()

        for queue_id in queue_ids:

            if (
                stop_event is not None
                and stop_event.is_set()
            ):

                return {
                    "status": "STOPPED",
                    "processed": processed,
                    "pause_worker": True
                }

            with app.app_context():

                try:

                    result = process_sync_record(
                        queue_id
                    )

                finally:

                    db.session.remove()

            publish_record_health(result)

            processed += 1

            if result.get("pause_worker"):

                return {
                    "status": result["status"],
                    "error_code": result.get(
                        "error_code"
                    ),
                    "processed": processed,
                    "pause_worker": True
                }

        return {
            "status": (
                "CYCLE_COMPLETED"
                if queue_ids
                else "IDLE"
            ),
            "processed": processed,
            "pause_worker": False
        }

    except Exception:

        return {
            "status": "BLOCKED",
            "error_code": "WORKER_CYCLE_FAILED",
            "processed": processed,
            "pause_worker": True
        }


def _run_sync_worker_unlocked(
    app,
    stop_event=None,
    poll_interval=DEFAULT_POLL_INTERVAL,
    batch_size=DEFAULT_BATCH_SIZE
):

    if (
        type(poll_interval) is not int
        or not 1 <= poll_interval <= 3600
    ):

        raise ValueError("INVALID_POLL_INTERVAL")

    if (
        type(batch_size) is not int
        or not 1 <= batch_size <= 100
    ):

        raise ValueError("INVALID_BATCH_SIZE")

    if stop_event is None:

        stop_event = threading.Event()

    while not stop_event.is_set():

        publish_worker_health("RUNNING")

        result = _run_sync_cycle_unlocked(
            app,
            stop_event=stop_event,
            batch_size=batch_size
        )

        publish_worker_health(
            result.get("status"),
            result.get("error_code")
        )

        if result.get("pause_worker"):

            return result

        stop_event.wait(poll_interval)

    return {
        "status": "STOPPED",
        "pause_worker": True
    }



def _run_with_worker_lock(operation):

    if not sync_enabled():

        return {
            "status": "DISABLED",
            "processed": 0,
            "pause_worker": True
        }

    if not demo_only_enabled():

        return {
            "status": "BLOCKED",
            "error_code": "DEMO_MODE_REQUIRED",
            "processed": 0,
            "pause_worker": True
        }

    try:

        lock = SyncWorkerLock()

        if not lock.acquire():

            return {
                "status": "BLOCKED",
                "error_code": "SYNC_WORKER_ALREADY_RUNNING",
                "processed": 0,
                "pause_worker": True
            }

        try:

            return operation()

        finally:

            lock.release()

    except Exception:

        return {
            "status": "BLOCKED",
            "error_code": "WORKER_LOCK_OR_EXECUTION_FAILED",
            "pause_worker": True
        }


def run_sync_cycle(
    app,
    stop_event=None,
    batch_size=DEFAULT_BATCH_SIZE
):

    return _run_with_worker_lock(
        lambda: _run_sync_cycle_unlocked(
            app,
            stop_event=stop_event,
            batch_size=batch_size
        )
    )


def run_sync_worker(
    app,
    stop_event=None,
    poll_interval=DEFAULT_POLL_INTERVAL,
    batch_size=DEFAULT_BATCH_SIZE
):

    if (
        type(poll_interval) is not int
        or not 1 <= poll_interval <= 3600
    ):

        raise ValueError("INVALID_POLL_INTERVAL")

    if (
        type(batch_size) is not int
        or not 1 <= batch_size <= 100
    ):

        raise ValueError("INVALID_BATCH_SIZE")

    return _run_with_worker_lock(
        lambda: _run_sync_worker_unlocked(
            app,
            stop_event=stop_event,
            poll_interval=poll_interval,
            batch_size=batch_size
        )
    )
