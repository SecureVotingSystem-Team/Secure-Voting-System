from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.synthetic_outbox_service import (
    require_synthetic_outbox_environment
)

from app.services.interactive_demo_payload import (
    generate_interactive_demo_payload
)

from flask_login import current_user, login_fresh

from app.services.vote_sync_payload import (
    validate_fictional_identity,
    validate_fictional_dataset
)


def save_simulated_transaction(election_id, candidate_name):

    require_synthetic_outbox_environment()

    if not current_user.is_authenticated:
        raise PermissionError("AUTHENTICATION_REQUIRED")

    if current_user.role != "admin" or not login_fresh():
        raise PermissionError("ADMIN_REQUIRED")

    validate_fictional_identity(current_user)
    validate_fictional_dataset(election_id)

    payload = generate_interactive_demo_payload(
        candidate_name
    )

    record = SyntheticResultOutbox(
        serial_number=payload["serial_number"],
        candidate_name=payload["candidate_name"],
        status="pending",
        retry_count=0
    )

    try:
        db.session.add(record)
        db.session.commit()

        return payload["serial_number"]

    except Exception:
        db.session.rollback()
        raise
