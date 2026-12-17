from app.extensions import db
from app.security.encryption import decrypt_vote_choice
from app.models import Vote, Candidate, Election, NonSecretVote
from app.services.non_secret_authorization import (
    require_non_secret_authorization
)


def validate_non_secret_transaction(
    vote, candidate, election, data
):
    notice_version = require_non_secret_authorization(
        election, data
    )

    if not isinstance(vote, Vote):
        raise ValueError("INVALID_VOTE")

    if not isinstance(candidate, Candidate):
        raise ValueError("INVALID_CANDIDATE")

    if not isinstance(election, Election):
        raise ValueError("INVALID_ELECTION")

    if vote not in db.session.new:
        raise ValueError("VOTE_NOT_NEW")

    if election.status != "active":
        raise PermissionError("ELECTION_NOT_ACTIVE")

    if vote.election_id != election.id:
        raise ValueError("VOTE_ELECTION_MISMATCH")

    if candidate.election_id != election.id:
        raise ValueError("CANDIDATE_ELECTION_MISMATCH")

    if not vote.encrypted_candidate:
        raise ValueError("ENCRYPTED_VOTE_MISSING")

    if not vote.serial_number:
        raise ValueError("RECEIPT_SERIAL_MISSING")


    if not isinstance(vote.encrypted_candidate, bytes):
        raise ValueError("INVALID_ENCRYPTED_VOTE")

    try:
        verified_candidate_id = decrypt_vote_choice(
            vote.encrypted_candidate
        )
    except Exception:
        raise ValueError(
            "ENCRYPTED_VOTE_VERIFICATION_FAILED"
        ) from None

    if verified_candidate_id != candidate.id:
        raise ValueError("ENCRYPTED_CANDIDATE_MISMATCH")

    if not isinstance(candidate.name, str):
        raise ValueError("INVALID_CANDIDATE_NAME")

    if not candidate.name.strip():
        raise ValueError("EMPTY_CANDIDATE_NAME")

    if len(candidate.name) > 100:
        raise ValueError("CANDIDATE_NAME_TOO_LONG")

    return notice_version



def queue_non_secret_vote(vote, candidate, election, data):

    # Prevent premature automatic flushing during validation.
    with db.session.no_autoflush:

        notice_version = validate_non_secret_transaction(
            vote, candidate, election, data
        )

    # Assign the original vote its database ID.
    db.session.flush()

    record = NonSecretVote(
        vote_id=vote.id,
        election_id=election.id,
        candidate_name=candidate.name,
        serial_number=vote.serial_number,
        notice_version=notice_version,
        status="pending",
        retry_count=0
    )

    db.session.add(record)
    db.session.flush()

    # The original voting route controls the commit.
    return record
