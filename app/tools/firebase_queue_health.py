"""Read-only aggregate Firebase queue monitoring."""

from datetime import datetime

from sqlalchemy import text

from app.extensions import db

from app.services.sync_pause_guard import (
    RETRYABLE_ERROR_CODES
)

from app.services.sync_database_guard import (
    verify_sync_database_protection,
    SyncDatabaseProtectionError
)


def read_firebase_queue_health():

    result = {
        "available": False,
        "database_protection": "unverified",
        "total_count": None,
        "pending_count": None,
        "synced_count": None,
        "failed_count": None,
        "retry_count": None,
        "blocked_count": None,
        "invalid_retry_count": None,
        "due_count": None,
        "invalid_status_count": None,
        "oldest_pending_age_seconds": None,
        "last_synced_at": None,
        "pause_required": None,
        "error_code": None
    }

    try:

        verify_sync_database_protection()

        result["database_protection"] = "verified"

        codes = sorted(RETRYABLE_ERROR_CODES)

        parameters = {
            f"code_{index}": code
            for index, code in enumerate(codes)
        }

        placeholders = ", ".join(
            f":code_{index}"
            for index in range(len(codes))
        )

        now = datetime.now()

        parameters["now"] = now.isoformat(sep=" ")

        statement = text(f'''
            SELECT
                COUNT(*) AS total_count,

                COUNT(CASE
                    WHEN status = 'pending'
                    THEN 1 END) AS pending_count,

                COUNT(CASE
                    WHEN status = 'synced'
                    THEN 1 END) AS synced_count,

                COUNT(CASE
                    WHEN status = 'failed'
                    THEN 1 END) AS failed_count,

                COUNT(CASE
                    WHEN status = 'pending'
                    AND last_error IN ({placeholders})
                    AND retry_count >= 1
                    AND next_retry_at IS NOT NULL
                    THEN 1 END) AS retry_count,

                COUNT(CASE
                    WHEN status = 'pending'
                    AND last_error IS NOT NULL
                    AND last_error NOT IN ({placeholders})
                    THEN 1 END) AS blocked_count,

                COUNT(CASE
                    WHEN status = 'pending'
                    AND (
                        (
                            last_error IS NULL
                            AND (
                                next_retry_at IS NOT NULL
                                OR retry_count != 0
                            )
                        )
                        OR
                        (
                            last_error IN ({placeholders})
                            AND (
                                next_retry_at IS NULL
                                OR retry_count < 1
                            )
                        )
                    )
                    THEN 1 END) AS invalid_retry_count,

                COUNT(CASE
                    WHEN status = 'pending'
                    AND (
                        next_retry_at IS NULL
                        OR next_retry_at <= :now
                    )
                    AND (
                        (
                            last_error IS NULL
                            AND retry_count = 0
                            AND next_retry_at IS NULL
                        )
                        OR
                        (
                            last_error IN ({placeholders})
                            AND retry_count >= 1
                            AND next_retry_at IS NOT NULL
                        )
                    )
                    THEN 1 END) AS due_count,

                COUNT(CASE
                    WHEN status NOT IN (
                        'pending', 'synced', 'failed'
                    )
                    OR status IS NULL
                    THEN 1 END) AS invalid_status_count,

                MIN(CASE
                    WHEN status = 'pending'
                    THEN created_at END) AS oldest_pending,

                MAX(CASE
                    WHEN status = 'synced'
                    THEN synced_at END) AS last_synced_at

            FROM digital_result_queue
        ''')

        row = db.session.execute(
            statement,
            parameters
        ).mappings().one()

        for key in (
            "total_count",
            "pending_count",
            "synced_count",
            "failed_count",
            "retry_count",
            "blocked_count",
            "invalid_retry_count",
            "due_count",
            "invalid_status_count"
        ):

            result[key] = int(row[key])

        if row["oldest_pending"] is not None:

            oldest = datetime.fromisoformat(
                row["oldest_pending"]
            )

            result["oldest_pending_age_seconds"] = round(
                max(0, (now - oldest).total_seconds()),
                2
            )

        if row["last_synced_at"] is not None:

            result["last_synced_at"] = (
                datetime.fromisoformat(
                    row["last_synced_at"]
                ).isoformat()
            )

        result["pause_required"] = any(
            result[key] > 0
            for key in (
                "failed_count",
                "blocked_count",
                "invalid_retry_count",
                "invalid_status_count"
            )
        )

        result["available"] = True

        return result

    except SyncDatabaseProtectionError:

        result["database_protection"] = "failed"
        result["error_code"] = "DATABASE_PROTECTION_FAILED"

        return result

    except Exception:

        result["error_code"] = "QUEUE_HEALTH_MEASUREMENT_FAILED"

        return result
