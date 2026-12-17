from flask_login import current_user, login_fresh

from app.extensions import db

from app.models import (
    SyntheticResultOutbox
)

from app.services.vote_sync_security import (
    require_vote_cloud_demo_environment
)

from app.services.vote_sync_payload import (
    validate_fictional_identity
)

from app.services.vote_sync_demo_payload import (
    generate_synthetic_payload,
    validate_synthetic_payload
)

from app.services.synthetic_outbox_guard import (
    verify_synthetic_outbox_triggers
)


def require_synthetic_outbox_environment():

    require_vote_cloud_demo_environment()

    connection = db.session.connection()

    driver = connection.connection.driver_connection

    verify_synthetic_outbox_triggers(driver)

    return True


def create_synthetic_outbox_record(election_id):

    require_synthetic_outbox_environment()

    if not current_user.is_authenticated:
        raise PermissionError(
            "AUTHENTICATION_REQUIRED"
        )

    if not login_fresh():
        raise PermissionError(
            "FRESH_LOGIN_REQUIRED"
        )

    if current_user.role != "admin":
        raise PermissionError(
            "ADMIN_REQUIRED"
        )

    validate_fictional_identity(current_user)

    payload = generate_synthetic_payload(
        election_id
    )

    payload = validate_synthetic_payload(
        payload
    )

    record = SyntheticResultOutbox(
        serial_number=payload["serial_number"],
        candidate_name=payload["candidate_name"],
        status="pending",
        retry_count=0
    )

    db.session.add(record)

    db.session.flush()

    return record
