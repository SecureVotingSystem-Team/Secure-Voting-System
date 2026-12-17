from app.extensions import db

from app.models import (
    User,
    Election,
    Candidate,
    VoteSyncAuthorization
)

from app.services.vote_sync_security import (
    require_vote_cloud_demo_environment,
    FICTIONAL_ELECTION_TITLE
)

from app.services.vote_sync_service import (
    FICTIONAL_CANDIDATES
)


def validate_fictional_identity(user):

    if user is None:
        raise PermissionError("USER_NOT_FOUND")

    if user.role not in {"admin", "voter"}:
        raise PermissionError("INVALID_FICTIONAL_ROLE")

    if not user.username.startswith("fictional_"):
        raise PermissionError("NONFICTIONAL_USERNAME")

    if not user.email.endswith("@example.invalid"):
        raise PermissionError("NONFICTIONAL_EMAIL")

    return True


def validate_fictional_dataset(election_id):

    require_vote_cloud_demo_environment()

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("INVALID_ELECTION_ID")

    for user in User.query.all():
        validate_fictional_identity(user)

    election = db.session.get(
        Election,
        election_id
    )

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.title != FICTIONAL_ELECTION_TITLE:
        raise PermissionError("NONFICTIONAL_ELECTION")

    if election.status not in {"active", "closed"}:
        raise PermissionError("INVALID_ELECTION_STATUS")

    authorization = (
        VoteSyncAuthorization.query
        .filter_by(election_id=election_id)
        .one_or_none()
    )

    if authorization is None:
        raise PermissionError("AUTHORIZATION_REQUIRED")

    if authorization.fictional_data_confirmed is not True:
        raise PermissionError("FICTIONAL_CONFIRMATION_REQUIRED")

    if authorization.export_enabled is not True:
        raise PermissionError("EXPORT_DISABLED")

    administrator = db.session.get(
        User,
        authorization.authorized_by
    )

    validate_fictional_identity(administrator)

    if administrator.role != "admin":
        raise PermissionError("INVALID_AUTHORIZER")

    candidates = Candidate.query.filter_by(
        election_id=election_id
    ).all()

    if len(candidates) != 3:
        raise PermissionError("INVALID_CANDIDATE_COUNT")

    names = {
        candidate.name
        for candidate in candidates
    }

    if names != FICTIONAL_CANDIDATES:
        raise PermissionError("NONFICTIONAL_CANDIDATES")

    return True
