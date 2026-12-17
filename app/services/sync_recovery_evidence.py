"""Read-only local synchronization recovery evidence."""

from datetime import datetime
from types import SimpleNamespace

from app.services.sync_recovery_readonly import (
    open_recovery_readonly_connection
)

from app.services.sync_worker_lock import (
    require_recovery_execution_owner
)

from app.services.sync_failure_latch import (
    get_failure_latch_reason
)

from app.services.sync_pause_guard import (
    validate_queue_metadata
)


EVIDENCE_ACTION = "investigate_firebase_persistence_failure"


def parse_evidence_timestamp(value):
    """Preserve invalid timestamps for metadata rejection."""

    if value is None:
        return None

    if type(value) is not str:
        return value

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return value


def inspect_local_recovery_evidence():

    owner = require_recovery_execution_owner(
        EVIDENCE_ACTION
    )

    try:

        with open_recovery_readonly_connection() as connection:

            marker_reason = get_failure_latch_reason()

            if marker_reason is None:
                marker_status = "ABSENT"

            elif marker_reason == "UNRESOLVED_SYNC_FAILURE_LATCH":
                marker_status = "PRESENT"

            else:
                marker_status = "UNAVAILABLE"

            rows = connection.execute(
                "SELECT status, retry_count, synced_at, "
                "next_retry_at, last_error "
                "FROM digital_result_queue ORDER BY id"
            ).fetchall()

            records = [
                SimpleNamespace(
                    status=row["status"],
                    retry_count=row["retry_count"],
                    synced_at=parse_evidence_timestamp(
                        row["synced_at"]
                    ),
                    next_retry_at=parse_evidence_timestamp(
                        row["next_retry_at"]
                    ),
                    last_error=row["last_error"]
                )
                for row in rows
            ]

            counts = {
                "pending": 0,
                "synced": 0,
                "failed": 0,
                "invalid": 0
            }

            issues = {
                "INVALID_QUEUE_STATUS": 0,
                "INVALID_PENDING_RETRY_STATE": 0,
                "INVALID_SYNCED_QUEUE_STATE": 0,
                "UNRESOLVED_FAILED_QUEUE_RECORD": 0,
                "UNRESOLVED_BLOCKED_QUEUE_RECORD": 0,
                "UNKNOWN_QUEUE_METADATA_ISSUE": 0
            }

            for record in records:

                status = record.status

                if status in ("pending", "synced", "failed"):
                    counts[status] += 1

                else:
                    counts["invalid"] += 1

                reason = validate_queue_metadata(record)

                if reason is not None:

                    if reason not in issues:
                        reason = "UNKNOWN_QUEUE_METADATA_ISSUE"

                    issues[reason] += 1

            issues = {
                code: count
                for code, count in issues.items()
                if count > 0
            }

            investigation_required = (
                marker_status != "ABSENT"
                or bool(issues)
            )

            result = {
                "status": "INSPECTED",
                "marker_status": marker_status,
                "queue_total": len(records),
                "queue_counts": counts,
                "metadata_issues": issues,
                "investigation_required": investigation_required,
                "marker_record_attribution_verified": False,
                "remote_outcome_verified": False,
                "synthetic_payloads_verified": False,
                "recovery_authorized": False,
                "resume_authorized": False,
                "read_only": True
            }

    except Exception:

        raise RuntimeError(
            "LOCAL_RECOVERY_EVIDENCE_INSPECTION_FAILED"
        ) from None

    if require_recovery_execution_owner(
        EVIDENCE_ACTION
    ) is not owner:

        raise PermissionError(
            "RECOVERY_OWNERSHIP_CHANGED"
        )

    return result
