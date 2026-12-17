from datetime import datetime, timezone, timedelta
from app.extensions import db
from app.models import NonSecretVote, Vote
from app.services.non_secret_cloud_authorization import (
    require_non_secret_cloud_authorization
)
from app.services.non_secret_authorization import (
    NOTICE_VERSION
)


def get_pending_non_secret_records(election_id):

    require_non_secret_cloud_authorization(
        election_id
    )

    now = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    records = (
        db.session.query(NonSecretVote)
        .join(
            Vote,
            NonSecretVote.vote_id == Vote.id
        )
        .filter(
            NonSecretVote.election_id == election_id,
            Vote.election_id == election_id,
            NonSecretVote.serial_number == Vote.serial_number,
            NonSecretVote.notice_version == NOTICE_VERSION,
            NonSecretVote.status == "pending",
            db.or_(
                NonSecretVote.next_retry_at.is_(None),
                NonSecretVote.next_retry_at <= now
            )
        )
        .order_by(NonSecretVote.id.asc())
        .limit(25)
        .all()
    )

    return records


def record_sync_failure(record_id, error):

    from app.services.main_firebase_retry import (
        classify_main_firebase_error
    )

    db.session.rollback()

    record = db.session.get(
        NonSecretVote, record_id
    )

    if record is None:
        raise RuntimeError("QUEUE_RECORD_NOT_FOUND")

    if record.status != "pending":
        return record.status

    action, code = classify_main_firebase_error(error)

    record.retry_count += 1
    record.last_error = code

    if action == "retry":

        delay = min(
            300,
            10 * (2 ** min(record.retry_count - 1, 5))
        )

        record.next_retry_at = (
            datetime.now(timezone.utc)
            .replace(tzinfo=None)
            + timedelta(seconds=delay)
        )

    else:

        record.status = "failed"
        record.next_retry_at = None

    db.session.commit()

    return record.status


def validate_pending_record(record):

    import re

    from app.models import Candidate
    from app.security.encryption import decrypt_vote_choice

    election = require_non_secret_cloud_authorization(
        record.election_id
    )

    if record.status != "pending":
        raise ValueError("INVALID_QUEUE_STATUS")

    if record.notice_version != NOTICE_VERSION:
        raise ValueError("INVALID_NOTICE_VERSION")

    vote = db.session.get(Vote, record.vote_id)

    if vote is None:
        raise ValueError("ORIGINAL_VOTE_NOT_FOUND")

    if vote.election_id != election.id:
        raise ValueError("ELECTION_MISMATCH")

    if vote.serial_number != record.serial_number:
        raise ValueError("SERIAL_MISMATCH")

    if not re.fullmatch(
        rf"VOTE-{election.id}-[A-F0-9]{{16}}",
        record.serial_number
    ):
        raise ValueError("INVALID_SERIAL_FORMAT")

    try:
        candidate_id = decrypt_vote_choice(
            vote.encrypted_candidate
        )
    except Exception:
        raise ValueError(
            "ENCRYPTED_VOTE_VERIFICATION_FAILED"
        ) from None

    candidate = db.session.get(
        Candidate, candidate_id
    )

    if candidate is None:
        raise ValueError("CANDIDATE_NOT_FOUND")

    if candidate.election_id != election.id:
        raise ValueError("CANDIDATE_ELECTION_MISMATCH")

    if candidate.name != record.candidate_name:
        raise ValueError("CANDIDATE_NAME_MISMATCH")

    return True


def prepare_non_secret_document(record):

    validate_pending_record(record)

    return {
        "collection": "main_non_secret_votes",
        "document_id": record.serial_number,
        "fields": {
            "election_id": {
                "integerValue": str(record.election_id)
            },
            "candidate_name": {
                "stringValue": record.candidate_name
            },
            "serial_number": {
                "stringValue": record.serial_number
            },
            "privacy_mode": {
                "stringValue": "non_secret"
            },
            "notice_version": {
                "stringValue": record.notice_version
            }
        }
    }


def mark_record_synchronized(record_id):

    record = db.session.get(NonSecretVote, record_id)

    if record is None:
        raise RuntimeError("QUEUE_RECORD_NOT_FOUND")

    require_non_secret_cloud_authorization(
        record.election_id
    )

    if record.status == "synced":
        return False

    if record.status != "pending":
        raise ValueError("INVALID_QUEUE_STATUS")

    record.status = "synced"

    record.synced_at = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    record.last_error = None
    record.next_retry_at = None

    db.session.commit()

    return True


def synchronize_non_secret_record(record_id, transport):

    record = db.session.get(NonSecretVote, record_id)

    if record is None:
        raise RuntimeError("QUEUE_RECORD_NOT_FOUND")

    require_non_secret_cloud_authorization(
        record.election_id
    )

    if record.status == "synced":
        return "synced"

    if record.status != "pending":
        return record.status

    try:
        document = prepare_non_secret_document(record)

        if transport(document) is not True:
            raise RuntimeError("CLOUD_DOCUMENT_MISMATCH")

    except Exception as error:
        return record_sync_failure(record_id, error)

    try:
        mark_record_synchronized(record_id)
    except Exception:
        db.session.rollback()
        raise RuntimeError(
            "LOCAL_SYNC_STATUS_UPDATE_FAILED"
        ) from None

    return "synced"


def send_non_secret_document(document):

    from app.services.main_firebase_rest import (
        MainFirebaseRESTClient
    )

    from app.services.firestore_verified_transport import (
        create_verified_document
    )

    if document["collection"] != "main_non_secret_votes":
        raise PermissionError("INVALID_COLLECTION")

    fields = document["fields"]

    if fields["privacy_mode"] != {
        "stringValue": "non_secret"
    }:
        raise PermissionError("SECRET_BALLOT_EXPORT_BLOCKED")

    election_id = int(
        fields["election_id"]["integerValue"]
    )

    require_non_secret_cloud_authorization(election_id)

    if document["document_id"] != fields["serial_number"]["stringValue"]:
        raise ValueError("SERIAL_MISMATCH")

    if set(fields) != {
        "election_id",
        "candidate_name",
        "serial_number",
        "privacy_mode",
        "notice_version"
    }:
        raise ValueError("INVALID_DOCUMENT_FIELDS")

    if fields["notice_version"] != {
        "stringValue": NOTICE_VERSION
    }:
        raise ValueError("INVALID_NOTICE_VERSION")

    client = MainFirebaseRESTClient()

    try:
        return create_verified_document(
            client,
            document["collection"],
            document["document_id"],
            fields
        )
    finally:
        client.close()
