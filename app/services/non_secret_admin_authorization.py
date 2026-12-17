"""Administrative authorization for non-secret elections."""

from flask import current_app

from app.services.main_backup_security import (
    require_main_backup_environment
)


def require_non_secret_draft_creation():

    if current_app.config.get(
        "VOTE_CLOUD_DEMO_ENABLED", False
    ):
        raise PermissionError("DEMO_ENVIRONMENT_BLOCKED")

    if not current_app.config.get(
        "NON_SECRET_DRAFT_CREATION_ENABLED", False
    ):
        raise PermissionError("DRAFT_CREATION_DISABLED")

    require_main_backup_environment()

    return True


def require_non_secret_activation(election, candidates):

    if election.privacy_mode != "non_secret":
        raise PermissionError("INVALID_PRIVACY_MODE")

    if election.status != "draft":
        raise PermissionError("DRAFT_ELECTION_REQUIRED")

    if current_app.config.get(
        "VOTE_CLOUD_DEMO_ENABLED", False
    ):
        raise PermissionError("DEMO_ENVIRONMENT_BLOCKED")

    if not current_app.config.get(
        "NON_SECRET_ACTIVATION_ENABLED", False
    ):
        raise PermissionError("ACTIVATION_DISABLED")

    if election.id not in current_app.config.get(
        "NON_SECRET_AUTHORIZED_ELECTION_IDS", ()
    ):
        raise PermissionError("ELECTION_NOT_AUTHORIZED")

    require_main_backup_environment()

    if election.end_date <= election.start_date:
        raise ValueError("INVALID_ELECTION_DATES")

    if len(candidates) < 2:
        raise ValueError("INSUFFICIENT_CANDIDATES")

    names = set()

    for candidate in candidates:

        if candidate.election_id != election.id:
            raise ValueError("CANDIDATE_ELECTION_MISMATCH")

        name = candidate.name

        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 100
        ):
            raise ValueError("INVALID_CANDIDATE_NAME")

        normalized = name.strip().casefold()

        if normalized in names:
            raise ValueError("DUPLICATE_CANDIDATE_NAME")

        names.add(normalized)

    return True
