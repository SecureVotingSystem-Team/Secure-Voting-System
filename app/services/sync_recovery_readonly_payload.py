"""Independent read-only synthetic recovery payload resolution."""

from datetime import datetime

from app.security.encryption import decrypt_vote_choice

from app.services.sync_worker_lock import (
    require_recovery_execution_owner
)

from app.services.sync_recovery_readonly import (
    open_recovery_readonly_connection
)

from app.services.digital_result_backup import (
    validate_demo_result,
    validate_cloud_export_payload
)


RECOVERY_ACTION = "investigate_firebase_persistence_failure"

EXPECTED_NAMES = frozenset({
    "Synthetic Candidate A",
    "Synthetic Candidate B",
    "Synthetic Candidate C"
})


def require_positive_id(value):

    if type(value) is not int or value <= 0:
        raise ValueError("INVALID_RECOVERY_IDENTIFIER")

    return value


def parse_required_timestamp(value):

    if type(value) is not str:
        raise ValueError("INVALID_RECOVERY_TIMESTAMP")

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(
            "INVALID_RECOVERY_TIMESTAMP"
        ) from None

    if parsed.tzinfo is not None:
        raise ValueError("INVALID_RECOVERY_TIMESTAMP")

    return parsed


def resolve_readonly_recovery_payload(queue_id):
    """Return validated synthetic evidence, never transmission authority."""

    require_positive_id(queue_id)

    owner = require_recovery_execution_owner(
        RECOVERY_ACTION
    )

    try:

        with open_recovery_readonly_connection() as connection:

            record = connection.execute(
                "SELECT id, election_id, serial_number, status "
                "FROM digital_result_queue WHERE id=?",
                (queue_id,)
            ).fetchone()

            if record is None:
                raise ValueError("QUEUE_RECORD_NOT_FOUND")

            if record["status"] != "pending":
                raise PermissionError("QUEUE_NOT_PENDING")

            election_id = require_positive_id(
                record["election_id"]
            )

            demos = connection.execute(
                "SELECT election_id, export_authorized, "
                "authorized_by, authorized_at "
                "FROM demo_elections WHERE election_id=?",
                (election_id,)
            ).fetchall()

            if len(demos) != 1:
                raise PermissionError("NOT_A_REGISTERED_DEMO")

            demo = demos[0]

            election = connection.execute(
                "SELECT title, description, status, "
                "start_date, end_date "
                "FROM elections WHERE id=?",
                (election_id,)
            ).fetchone()

            if election is None:
                raise ValueError("ELECTION_NOT_FOUND")

            if (
                election["title"] != "SYNTHETIC DEMONSTRATION"
                or election["description"] != (
                    "Generated test data only. "
                    "Not an actual voting election."
                )
            ):
                raise PermissionError(
                    "INVALID_SYNTHETIC_ELECTION_MARKER"
                )

            if election["status"] != "closed":
                raise PermissionError("ELECTION_NOT_CLOSED")

            start = parse_required_timestamp(
                election["start_date"]
            )

            end = parse_required_timestamp(
                election["end_date"]
            )

            now = datetime.now()

            if start >= end:
                raise PermissionError(
                    "INVALID_ELECTION_CHRONOLOGY"
                )

            if end > now:
                raise PermissionError("ELECTION_NOT_ENDED")

            if connection.execute(
                "SELECT EXISTS("
                "SELECT 1 FROM votes WHERE election_id=?"
                ")",
                (election_id,)
            ).fetchone()[0]:

                raise PermissionError(
                    "ACTUAL_BALLOTS_PRESENT"
                )

            if connection.execute(
                "SELECT EXISTS("
                "SELECT 1 FROM voter_participation "
                "WHERE election_id=?"
                ")",
                (election_id,)
            ).fetchone()[0]:

                raise PermissionError(
                    "VOTER_PARTICIPATION_PRESENT"
                )

            if (
                type(demo["export_authorized"]) is not int
                or demo["export_authorized"] != 1
            ):
                raise PermissionError(
                    "DEMO_EXPORT_NOT_AUTHORIZED"
                )

            authorizer_id = require_positive_id(
                demo["authorized_by"]
            )

            authorized_at = parse_required_timestamp(
                demo["authorized_at"]
            )

            if authorized_at < end or authorized_at > now:
                raise PermissionError(
                    "INVALID_DEMO_AUTHORIZATION_TIME"
                )

            authorizer = connection.execute(
                "SELECT id, role FROM users WHERE id=?",
                (authorizer_id,)
            ).fetchone()

            if (
                authorizer is None
                or authorizer["id"] != authorizer_id
                or authorizer["role"] != "admin"
            ):
                raise PermissionError(
                    "DEMO_AUTHORIZER_ROLE_INVALID"
                )

            candidates = connection.execute(
                "SELECT id, name FROM candidates "
                "WHERE election_id=?",
                (election_id,)
            ).fetchall()

            candidate_map = {
                require_positive_id(item["id"]): item["name"]
                for item in candidates
            }

            if (
                len(candidates) != 3
                or len(candidate_map) != 3
                or set(candidate_map.values()) != EXPECTED_NAMES
            ):
                raise PermissionError(
                    "INVALID_SYNTHETIC_CANDIDATES"
                )

            records = connection.execute(
                "SELECT id, election_id, serial_number, "
                "encrypted_candidate "
                "FROM digital_result_queue "
                "WHERE election_id=?",
                (election_id,)
            ).fetchall()

            if len(records) != 3:
                raise PermissionError(
                    "INVALID_DEMO_QUEUE_BATCH"
                )

            resolved_ids = {}
            serials = set()
            payloads = {}

            for item in records:

                item_id = require_positive_id(item["id"])

                if item["election_id"] != election_id:
                    raise PermissionError(
                        "RECOVERY_ELECTION_MISMATCH"
                    )

                encrypted = item["encrypted_candidate"]

                if type(encrypted) is not bytes or not encrypted:
                    raise ValueError(
                        "INVALID_ENCRYPTED_CANDIDATE"
                    )

                candidate_id = decrypt_vote_choice(
                    encrypted
                )

                if (
                    type(candidate_id) is not int
                    or candidate_id not in candidate_map
                ):
                    raise PermissionError(
                        "INVALID_QUEUE_CANDIDATE"
                    )

                payload = validate_demo_result(
                    item["serial_number"],
                    candidate_map[candidate_id],
                    election_id
                )

                if payload["serial_number"] in serials:
                    raise PermissionError(
                        "DUPLICATE_DEMO_SERIAL"
                    )

                serials.add(payload["serial_number"])

                resolved_ids[item_id] = candidate_id
                payloads[item_id] = payload

            if (
                len(resolved_ids) != 3
                or set(resolved_ids.values()) != set(candidate_map)
            ):
                raise PermissionError(
                    "INVALID_SYNTHETIC_RESULT_DISTRIBUTION"
                )

            result = {
                "queue_id": queue_id,
                "election_id": election_id,
                "payload": payloads[queue_id]
            }

            result["payload"] = dict(
                validate_cloud_export_payload(
                    result,
                    queue_id
                )
            )

    except Exception:

        raise RuntimeError(
            "RECOVERY_READONLY_PAYLOAD_RESOLUTION_FAILED"
        ) from None

    if require_recovery_execution_owner(
        RECOVERY_ACTION
    ) is not owner:

        raise PermissionError(
            "RECOVERY_OWNERSHIP_CHANGED"
        )

    return result
