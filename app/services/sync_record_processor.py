import os

from app.extensions import db

from app.services.sync_failure_latch import (
    create_failure_latch,
    create_owned_failure_latch,
    verify_owned_failure_latch,
    clear_owned_failure_latch
)


from app.services.digital_result_backup import (
    upload_demo_result,
    DigitalResultSyncError
)

from app.services.sync_database_guard import (
    verify_sync_database_protection,
    SyncDatabaseProtectionError
)

from app.services.sync_retry_policy import (
    is_retry_due
)

from app.services.sync_queue_state import (
    get_pending_record,
    mark_queue_synced,
    schedule_queue_retry,
    mark_queue_blocked,
    mark_queue_failed
)


from app.services.sync_pause_guard import (
    get_persistent_pause_reason
)


def persist_processing_failure(queue_id, error_code):

    from app.services.sync_worker_lock import (
        get_current_record_owner
    )

    try:

        record_owner = get_current_record_owner(queue_id)

    except Exception:

        record_owner = None

    if (
        type(queue_id) is not int
        or queue_id <= 0
        or record_owner is None
    ):

        return {
            "status": "BLOCKED",
            "error_code": "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
            "pause_worker": True
        }


    try:

        db.session.rollback()

        verify_sync_database_protection()

        mark_queue_blocked(
            queue_id,
            error_code
        )

    except Exception:

        try:

            db.session.rollback()

        except Exception:

            pass

        try:

            create_failure_latch()

        except Exception:

            # Storage may be unavailable or a marker may
            # already exist. Never resume synchronization.

            pass

        return {
            "status": "BLOCKED",
            "error_code": "FAILURE_PERSISTENCE_FAILED",
            "pause_worker": True
        }

    return {
        "status": "BLOCKED",
        "error_code": error_code,
        "pause_worker": True
    }


def finalize_owned_sync_result(queue_id, owner, result):

    from app.services.sync_worker_lock import (
        get_current_record_owner
    )

    try:

        record_owner = get_current_record_owner(queue_id)

    except Exception:

        record_owner = None

    if (
        type(queue_id) is not int
        or queue_id <= 0
        or record_owner is None
    ):

        return {
            "status": "BLOCKED",
            "error_code": "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
            "pause_worker": True
        }


    if getattr(owner, "record_owner", None) is not record_owner:

        return {
            "status": "BLOCKED",
            "error_code": "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID",
            "pause_worker": True
        }


    from app.models import DigitalResultQueue

    from app.services.sync_pause_guard import (
        validate_queue_metadata
    )

    try:

        db.session.rollback()

        verify_sync_database_protection()

        record = db.session.get(
            DigitalResultQueue,
            queue_id,
            populate_existing=True
        )

        if record is None:

            raise RuntimeError(
                "COMMITTED_QUEUE_RECORD_MISSING"
            )

        if validate_queue_metadata(record) is not None:

            raise RuntimeError(
                "COMMITTED_QUEUE_METADATA_INVALID"
            )

        if result.get("status") == "SYNCED":

            if record.status != "synced":

                raise RuntimeError(
                    "COMMITTED_SYNC_STATE_MISMATCH"
                )

        elif result.get("status") == "RETRY_SCHEDULED":

            if (
                record.status != "pending"
                or record.retry_count != result["retry_count"]
                or record.next_retry_at != result["next_retry_at"]
                or record.last_error != result["error_code"]
            ):

                raise RuntimeError(
                    "COMMITTED_RETRY_STATE_MISMATCH"
                )

        else:

            raise RuntimeError(
                "UNSAFE_MARKER_CLEARANCE_RESULT"
            )

        db.session.rollback()

    except Exception:

        try:

            db.session.rollback()

        except Exception:

            pass

        return {
            "status": "BLOCKED",
            "error_code": "SYNC_COMMITTED_STATE_UNCONFIRMED",
            "pause_worker": True
        }

    try:

        clear_owned_failure_latch(owner)

    except Exception:

        return {
            "status": "BLOCKED",
            "error_code": "SYNC_FAILURE_LATCH_CLEARANCE_FAILED",
            "pause_worker": True
        }

    return result


def _process_sync_record_locked(queue_id):

    from app.services.sync_worker_lock import (
        get_current_execution_lock,
        get_current_record_owner
    )

    if get_current_execution_lock() is None:

        return {
            "status": "BLOCKED",
            "error_code": "WORKER_LOCK_OWNERSHIP_REQUIRED",
            "pause_worker": True
        }


    if get_current_record_owner(queue_id) is None:

        return {
            "status": "BLOCKED",
            "error_code": "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
            "pause_worker": True
        }

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() != "true":

        return {
            "status": "DISABLED",
            "pause_worker": True
        }

    if os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() != "true":

        return {
            "status": "BLOCKED",
            "error_code": "DEMO_MODE_REQUIRED",
            "pause_worker": True
        }

    if type(queue_id) is not int or queue_id <= 0:

        return {
            "status": "REJECTED",
            "error_code": "INVALID_QUEUE_ID",
            "pause_worker": True
        }

    try:

        verify_sync_database_protection()

        try:

            pause_reason = get_persistent_pause_reason()

        except Exception:

            db.session.rollback()

            return {
                "status": "BLOCKED",
                "error_code": "PERSISTENT_PAUSE_CHECK_FAILED",
                "pause_worker": True
            }

        if pause_reason is not None:

            db.session.rollback()

            return {
                "status": "BLOCKED",
                "error_code": pause_reason,
                "pause_worker": True
            }

        record = get_pending_record(queue_id)

        due = is_retry_due(
            record.next_retry_at
        )

        db.session.rollback()

        if not due:

            return {
                "status": "DEFERRED",
                "pause_worker": False
            }

        try:

            owner = create_owned_failure_latch()

            if not verify_owned_failure_latch(owner):

                raise RuntimeError(
                    "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID"
                )

        except Exception:

            return {
                "status": "BLOCKED",
                "error_code": "SYNC_FAILURE_LATCH_CREATION_FAILED",
                "pause_worker": True
            }

        try:

            result = upload_demo_result(
                queue_id,
                owner=owner
            )

        except DigitalResultSyncError as error:

            db.session.rollback()

            if error.code == "SYNC_DISABLED":

                return {
                    "status": "DISABLED",
                    "pause_worker": True
                }

            if error.code == "RETRY_NOT_DUE":

                return {
                    "status": "BLOCKED",
                    "error_code": "RETRY_NOT_DUE",
                    "pause_worker": True
                }

            if error.code in (
                "PERSISTENT_SYNC_PAUSE",
                "WORKER_LOCK_OWNERSHIP_REQUIRED",
                "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
                "SYNC_FAILURE_LATCH_OWNERSHIP_REQUIRED",
                "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID",
                "SYNC_FAILURE_LATCH_UNAVAILABLE",
                "UNRESOLVED_SYNC_FAILURE_LATCH",
                "PERSISTENT_PAUSE_CHECK_FAILED",
                "DATABASE_PROTECTION_FAILED",
                "DATABASE_PROTECTION_CHECK_FAILED"
            ):

                return {
                    "status": "BLOCKED",
                    "error_code": error.code,
                    "pause_worker": True
                }

            if error.blocked:

                mark_queue_blocked(
                    queue_id,
                    error.code
                )

                return {
                    "status": "BLOCKED",
                    "error_code": error.code,
                    "pause_worker": True
                }

            if error.retryable:

                retry = schedule_queue_retry(
                    queue_id,
                    error.code
                )

                if retry.get("status") != "RETRY_SCHEDULED":

                    raise RuntimeError(
                        "UNCONFIRMED_RETRY_PERSISTENCE"
                    )

                return finalize_owned_sync_result(
                    queue_id,
                    owner,
                    {
                        "status": "RETRY_SCHEDULED",
                        "error_code": error.code,
                        "retry_count": retry["retry_count"],
                        "next_retry_at": retry["next_retry_at"],
                        "pause_worker": False
                    }
                )

            mark_queue_failed(
                queue_id,
                error.code
            )

            return {
                "status": "FAILED",
                "error_code": error.code,
                "pause_worker": True
            }

        db.session.rollback()

        if isinstance(result, dict):

            outcome = result.get("status")

        else:

            outcome = result

        if outcome not in (
            "CREATED",
            "ALREADY_EXISTS"
        ):

            return persist_processing_failure(
                queue_id,
                "UNEXPECTED_UPLOAD_RESULT"
            )

        persisted = mark_queue_synced(queue_id)

        if persisted != "SYNCED":

            raise RuntimeError(
                "UNCONFIRMED_SYNC_PERSISTENCE"
            )

        return finalize_owned_sync_result(
            queue_id,
            owner,
            {
                "status": "SYNCED",
                "cloud_result": outcome,
                "pause_worker": False
            }
        )

    except SyncDatabaseProtectionError:

        db.session.rollback()

        return {
            "status": "BLOCKED",
            "error_code": "DATABASE_PROTECTION_FAILED",
            "pause_worker": True
        }

    except (ValueError, PermissionError):

        db.session.rollback()

        return persist_processing_failure(
            queue_id,
            "QUEUE_VALIDATION_FAILED"
        )

    except Exception:

        db.session.rollback()

        return persist_processing_failure(
            queue_id,
            "SYNC_PROCESSING_FAILED"
        )



def process_sync_record(queue_id):

    from app.services.sync_worker_lock import (
        SyncWorkerLock,
        get_current_execution_lock,
        get_current_record_owner,
        record_execution_scope
    )

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() != "true":

        return {
            "status": "DISABLED",
            "pause_worker": True
        }

    if os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() != "true":

        return {
            "status": "BLOCKED",
            "error_code": "DEMO_MODE_REQUIRED",
            "pause_worker": True
        }

    if type(queue_id) is not int or queue_id <= 0:

        return {
            "status": "REJECTED",
            "error_code": "INVALID_QUEUE_ID",
            "pause_worker": True
        }

    try:

        existing = get_current_execution_lock()

        if existing is not None:

            if get_current_record_owner() is not None:

                return {
                    "status": "BLOCKED",
                    "error_code": "RECORD_EXECUTION_ALREADY_ACTIVE",
                    "pause_worker": True
                }

            with record_execution_scope(queue_id):

                return _process_sync_record_locked(queue_id)

        lock = SyncWorkerLock()

        if not lock.acquire():

            return {
                "status": "BLOCKED",
                "error_code": "SYNC_WORKER_ALREADY_RUNNING",
                "pause_worker": True
            }

        try:

            with record_execution_scope(queue_id):

                return _process_sync_record_locked(queue_id)

        finally:

            lock.release()

    except Exception:

        return {
            "status": "BLOCKED",
            "error_code": "WORKER_LOCK_OR_EXECUTION_FAILED",
            "pause_worker": True
        }
