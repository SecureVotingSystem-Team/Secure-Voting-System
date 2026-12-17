import re

from flask_login import current_user

from app.extensions import db

from app.models import (
    User,
    Election,
    Candidate,
    Vote,
    VoteSyncQueue,
    VoteSyncAuthorization
)

from app.services.vote_sync_security import (
    vote_cloud_demo_enabled,
    require_vote_cloud_demo_environment,
    FICTIONAL_ELECTION_TITLE
)


FICTIONAL_CANDIDATES = frozenset({
    "Fictional Candidate A",
    "Fictional Candidate B",
    "Fictional Candidate C"
})


def queue_vote_for_cloud(vote, candidate):

    if not vote_cloud_demo_enabled():
        return None

    with db.session.no_autoflush:
        return _prepare_vote_queue(vote, candidate)


def _prepare_vote_queue(vote, candidate):

    require_vote_cloud_demo_environment()

    if not current_user.is_authenticated:
        raise PermissionError("AUTHENTICATION_REQUIRED")

    if current_user.role != "voter":
        raise PermissionError("VOTER_REQUIRED")

    voter = db.session.get(User, current_user.id)

    if voter is None or voter.role != "voter":
        raise PermissionError("INVALID_VOTER")

    if not voter.username.startswith("fictional_"):
        raise PermissionError("FICTIONAL_VOTER_REQUIRED")

    if not voter.email.endswith("@example.invalid"):
        raise PermissionError("FICTIONAL_EMAIL_REQUIRED")

    if not isinstance(vote, Vote):
        raise ValueError("INVALID_VOTE")

    if not isinstance(candidate, Candidate):
        raise ValueError("INVALID_CANDIDATE")

    election = db.session.get(
        Election,
        vote.election_id
    )

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.title != FICTIONAL_ELECTION_TITLE:
        raise PermissionError("FICTIONAL_ELECTION_REQUIRED")

    if election.status != "active":
        raise PermissionError("ACTIVE_ELECTION_REQUIRED")

    authorization = VoteSyncAuthorization.query.filter_by(
        election_id=election.id
    ).one_or_none()

    if authorization is None:
        raise PermissionError("VOTE_EXPORT_NOT_AUTHORIZED")

    if authorization.fictional_data_confirmed is not True:
        raise PermissionError("FICTIONAL_CONFIRMATION_REQUIRED")

    if authorization.export_enabled is not True:
        raise PermissionError("VOTE_EXPORT_DISABLED")

    administrator = db.session.get(
        User,
        authorization.authorized_by
    )

    if administrator is None or administrator.role != "admin":
        raise PermissionError("INVALID_EXPORT_AUTHORIZER")

    if candidate.election_id != election.id:
        raise ValueError("CANDIDATE_ELECTION_MISMATCH")

    if candidate.name not in FICTIONAL_CANDIDATES:
        raise PermissionError("FICTIONAL_CANDIDATE_REQUIRED")

    expected_serial = (
        rf"VOTE-{election.id}-[A-F0-9]{{16}}"
    )

    if not isinstance(vote.serial_number, str):
        raise ValueError("INVALID_VOTE_SERIAL")

    if not re.fullmatch(
        expected_serial,
        vote.serial_number
    ):
        raise ValueError("INVALID_VOTE_SERIAL")

    if not isinstance(vote.encrypted_candidate, bytes):
        raise ValueError("INVALID_ENCRYPTED_CANDIDATE")

    if not vote.encrypted_candidate:
        raise ValueError("EMPTY_ENCRYPTED_CANDIDATE")

    if vote not in db.session.new:
        raise PermissionError("NEW_VOTE_REQUIRED")

    from app.security.encryption import decrypt_vote_choice

    try:
        decrypted_candidate = decrypt_vote_choice(
            vote.encrypted_candidate
        )
    except Exception:
        raise ValueError(
            "VOTE_DECRYPTION_FAILED"
        ) from None

    if type(decrypted_candidate) is not int:
        raise ValueError("INVALID_DECRYPTED_CANDIDATE")

    if decrypted_candidate != candidate.id:
        raise ValueError("ENCRYPTED_CANDIDATE_MISMATCH")

    db.session.flush()

    if vote.id is None:
        raise RuntimeError("VOTE_ID_UNAVAILABLE")

    queue_record = VoteSyncQueue(
        vote_id=vote.id,
        election_id=vote.election_id,
        serial_number=vote.serial_number,
        encrypted_candidate=vote.encrypted_candidate,
        status="pending",
        retry_count=0
    )

    db.session.add(queue_record)
    db.session.flush()

    return queue_record
