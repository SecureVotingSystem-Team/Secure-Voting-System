from flask import current_app
from app.extensions import db
from app.models import Election
from app.services.main_backup_security import (
    require_main_backup_environment
)


def require_non_secret_cloud_authorization(election_id):
    from app.services.local_test_election_cleanup import is_local_test
    if is_local_test(election_id):
        raise PermissionError("LOCAL_TEST_EXPORT_BLOCKED")

    require_main_backup_environment()

    if not current_app.config.get(
        "NON_SECRET_FIREBASE_SYNC_ENABLED", False
    ):
        raise PermissionError("NON_SECRET_EXPORT_DISABLED")

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("INVALID_ELECTION_ID")

    if election_id not in current_app.config.get(
        "NON_SECRET_AUTHORIZED_ELECTION_IDS", ()
    ):
        raise PermissionError("ELECTION_NOT_AUTHORIZED")

    election = db.session.get(Election, election_id)

    if election is None:
        raise PermissionError("ELECTION_NOT_FOUND")

    if election.privacy_mode != "non_secret":
        raise PermissionError("SECRET_BALLOT_EXPORT_BLOCKED")

    if election.status not in ("active", "closed"):
        raise PermissionError("INVALID_ELECTION_STATUS")

    return election
