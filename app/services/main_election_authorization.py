from flask import current_app

from app.models import Election
from app.extensions import db

from app.services.main_backup_security import (
    require_main_backup_environment
)


def require_main_election_authorization(election_id):
    from app.services.local_test_election_cleanup import is_local_test
    if is_local_test(election_id):
        raise PermissionError("LOCAL_TEST_EXPORT_BLOCKED")

    require_main_backup_environment()

    if type(election_id) is not int or election_id <= 0:
        raise PermissionError("INVALID_ELECTION_ID")

    authorized = current_app.config.get(
        "MAIN_AUTHORIZED_ELECTION_IDS", ()
    )

    if election_id not in authorized:
        raise PermissionError("ELECTION_EXPORT_NOT_AUTHORIZED")

    election = db.session.get(Election, election_id)

    if election is None:
        raise PermissionError("ELECTION_NOT_FOUND")

    if election.status != "closed":
        raise PermissionError("ELECTION_NOT_CLOSED")

    return election
