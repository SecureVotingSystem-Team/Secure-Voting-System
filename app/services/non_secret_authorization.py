from flask import current_app


NOTICE_VERSION = "non-secret-v1"


def require_non_secret_authorization(election, data):

    if election.privacy_mode != "non_secret":
        raise PermissionError("INVALID_PRIVACY_MODE")

    if not current_app.config.get(
        "NON_SECRET_VOTING_ENABLED", False
    ):
        raise PermissionError("NON_SECRET_VOTING_DISABLED")

    if election.id not in current_app.config.get(
        "NON_SECRET_AUTHORIZED_ELECTION_IDS", ()
    ):
        raise PermissionError("ELECTION_NOT_AUTHORIZED")

    if current_app.config.get(
        "VOTE_CLOUD_DEMO_ENABLED", False
    ):
        raise PermissionError("DEMO_ENVIRONMENT_BLOCKED")

    if not isinstance(data, dict):
        raise PermissionError("INVALID_REQUEST")

    if data.get("privacy_acknowledged") is not True:
        raise PermissionError("CONSENT_REQUIRED")

    if data.get("privacy_notice_version") != NOTICE_VERSION:
        raise PermissionError("INVALID_NOTICE_VERSION")

    return NOTICE_VERSION
