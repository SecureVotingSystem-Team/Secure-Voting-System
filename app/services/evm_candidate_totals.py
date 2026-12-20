from sqlalchemy import select, func

from app.extensions import db
from app.models import Election, Candidate, Vote

from app.security.encryption import decrypt_vote_choice


def calculate_evm_candidate_totals(election_id, *, for_export=True):

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("INVALID_ELECTION_ID")

    from app.services.local_test_election_cleanup import is_local_test
    if for_export and is_local_test(election_id):
        raise PermissionError("LOCAL_TEST_EXPORT_BLOCKED")

    election = db.session.get(Election, election_id)

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.status != "closed":
        raise PermissionError("ELECTION_NOT_CLOSED")

    candidates = Candidate.query.filter_by(
        election_id=election_id
    ).all()

    if not candidates:
        raise ValueError("NO_CANDIDATES_FOUND")

    counts = {
        candidate.id: 0
        for candidate in candidates
    }

    ballots = db.session.execute(
        select(Vote.encrypted_candidate).where(
            Vote.election_id == election_id
        )
    ).scalars()

    for encrypted_ballot in ballots:

        candidate_id = decrypt_vote_choice(
            encrypted_ballot
        )

        if candidate_id not in counts:
            raise ValueError("INVALID_BALLOT_CANDIDATE")

        counts[candidate_id] += 1

    total_votes = db.session.execute(
        select(func.count(Vote.id)).where(
            Vote.election_id == election_id
        )
    ).scalar_one()

    if for_export and total_votes < 10:
        raise PermissionError("INSUFFICIENT_BALLOTS_FOR_EXPORT")

    if sum(counts.values()) != total_votes:
        raise RuntimeError("VOTE_COUNT_MISMATCH")

    return {
        "election_id": election_id,
        "candidate_totals": [
            {
                "candidate_id": candidate.id,
                "candidate_name": candidate.name,
                "total_votes": counts[candidate.id]
            }
            for candidate in candidates
        ],
        "total_votes": total_votes
    }
