from app.extensions import db
from app.models import Vote, BallotBackupQueue


def queue_ballot_backup(vote):

    if not isinstance(vote, Vote):
        raise ValueError("INVALID_VOTE")

    from app.services.local_test_election_cleanup import is_local_test
    if is_local_test(vote.election_id):
        raise PermissionError("LOCAL_TEST_EXPORT_BLOCKED")

    if vote not in db.session.new:
        raise ValueError("VOTE_NOT_NEW")

    if not isinstance(vote.encrypted_candidate, bytes):
        raise ValueError("INVALID_ENCRYPTED_BALLOT")

    if not vote.encrypted_candidate:
        raise ValueError("EMPTY_ENCRYPTED_BALLOT")

    db.session.flush()

    record = BallotBackupQueue(
        vote_id=vote.id,
        status="pending",
        retry_count=0
    )

    db.session.add(record)
    db.session.flush()

    return record
