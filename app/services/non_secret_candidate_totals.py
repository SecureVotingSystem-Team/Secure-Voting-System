from app.extensions import db
from app.models import Candidate, Vote, NonSecretVote

from app.security.encryption import decrypt_vote_choice

from app.services.non_secret_cloud_authorization import (
    require_non_secret_cloud_authorization
)

from app.services.non_secret_authorization import NOTICE_VERSION


def calculate_non_secret_candidate_totals(election_id):

    election = require_non_secret_cloud_authorization(
        election_id
    )

    if election.status != "closed":
        raise PermissionError("ELECTION_NOT_CLOSED")

    candidates = (
        db.session.query(Candidate)
        .filter_by(election_id=election_id)
        .order_by(Candidate.id.asc())
        .all()
    )

    candidate_map = {
        candidate.id: candidate.name
        for candidate in candidates
    }

    counts = {
        candidate.id: 0
        for candidate in candidates
    }

    votes = (
        db.session.query(Vote)
        .filter_by(election_id=election_id)
        .all()
    )

    records = (
        db.session.query(NonSecretVote)
        .filter_by(election_id=election_id)
        .all()
    )

    record_map = {
        record.vote_id: record
        for record in records
    }

    if len(record_map) != len(records):
        raise ValueError("DUPLICATE_VOTE_RECORD")

    if len(records) != len(votes):
        raise ValueError("INCOMPLETE_VOTE_RECORDS")

    for vote in votes:

        record = record_map.get(vote.id)

        if record is None:
            raise ValueError("MISSING_VOTE_RECORD")

        if record.serial_number != vote.serial_number:
            raise ValueError("SERIAL_MISMATCH")

        if record.notice_version != NOTICE_VERSION:
            raise ValueError("INVALID_NOTICE_VERSION")

        try:
            candidate_id = decrypt_vote_choice(
                vote.encrypted_candidate
            )
        except Exception:
            raise ValueError(
                "ENCRYPTED_VOTE_VERIFICATION_FAILED"
            ) from None

        if candidate_id not in candidate_map:
            raise ValueError("INVALID_CANDIDATE")

        if record.candidate_name != candidate_map[candidate_id]:
            raise ValueError("CANDIDATE_NAME_MISMATCH")

        counts[candidate_id] += 1

    if sum(counts.values()) != len(votes):
        raise ValueError("TOTAL_VOTE_COUNT_MISMATCH")

    return {
        "election_id": election_id,
        "election_status": election.status,
        "total_votes": len(votes),
        "candidate_totals": [
            {
                "candidate_id": candidate.id,
                "candidate_name": candidate.name,
                "total_votes": counts[candidate.id]
            }
            for candidate in candidates
        ]
    }
