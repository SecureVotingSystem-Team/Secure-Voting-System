from flask_login import current_user, login_fresh

from app.extensions import db

from app.models import (
    User,
    Election,
    Candidate,
    Vote,
    VoterParticipation,
    VoteSyncAuthorization
)

from app.services.vote_sync_security import (
    require_vote_cloud_demo_environment,
    FICTIONAL_ELECTION_TITLE
)

from app.services.vote_sync_service import (
    FICTIONAL_CANDIDATES
)


def authorize_fictional_election(
    election_id,
    fictional_confirmation
):

    require_vote_cloud_demo_environment()

    if not current_user.is_authenticated:
        raise PermissionError("AUTHENTICATION_REQUIRED")

    if not login_fresh():
        raise PermissionError("FRESH_LOGIN_REQUIRED")

    if current_user.role != "admin":
        raise PermissionError("ADMIN_REQUIRED")

    administrator = db.session.get(
        User,
        current_user.id
    )

    if administrator is None:
        raise PermissionError("ADMIN_NOT_FOUND")

    if administrator.role != "admin":
        raise PermissionError("ADMIN_REQUIRED")

    if not administrator.username.startswith("fictional_"):
        raise PermissionError("FICTIONAL_ADMIN_REQUIRED")

    if not administrator.email.endswith("@example.invalid"):
        raise PermissionError("FICTIONAL_ADMIN_EMAIL_REQUIRED")

    if fictional_confirmation is not True:
        raise PermissionError("EXPLICIT_CONFIRMATION_REQUIRED")

    election = db.session.get(
        Election,
        election_id
    )

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.title != FICTIONAL_ELECTION_TITLE:
        raise PermissionError("FICTIONAL_ELECTION_REQUIRED")

    if election.status != "draft":
        raise PermissionError("DRAFT_ELECTION_REQUIRED")

    existing = VoteSyncAuthorization.query.filter_by(
        election_id=election.id
    ).one_or_none()

    if existing is not None:
        raise PermissionError("ALREADY_AUTHORIZED")

    candidates = Candidate.query.filter_by(
        election_id=election.id
    ).all()

    candidate_names = {
        candidate.name
        for candidate in candidates
    }

    if len(candidates) != 3:
        raise PermissionError("THREE_FICTIONAL_CANDIDATES_REQUIRED")

    if candidate_names != FICTIONAL_CANDIDATES:
        raise PermissionError("INVALID_FICTIONAL_CANDIDATES")

    if Vote.query.filter_by(
        election_id=election.id
    ).first() is not None:

        raise PermissionError("EXISTING_VOTES_NOT_ALLOWED")

    if VoterParticipation.query.filter_by(
        election_id=election.id
    ).first() is not None:

        raise PermissionError(
            "EXISTING_PARTICIPATION_NOT_ALLOWED"
        )

    authorization = VoteSyncAuthorization(
        election_id=election.id,
        authorized_by=administrator.id,
        fictional_data_confirmed=True,
        export_enabled=True
    )

    db.session.add(authorization)
    db.session.flush()

    return authorization
