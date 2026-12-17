import hmac
import os

from sqlalchemy import text

from run_synthetic_export import create_export_app
from app.extensions import db
from app.models import SyntheticResultOutbox
from app.services.vote_sync_security import (
    verify_fictional_database_identity
)
from app.services.synthetic_outbox_guard import (
    verify_synthetic_outbox_triggers
)
from app.services.interactive_demo_payload import (
    generate_interactive_demo_payload
)


def save_demo_result(candidate_name, operator_token):

    expected = os.environ.get("INTERACTIVE_DEMO_OPERATOR_TOKEN")

    if not expected or not isinstance(operator_token, str):
        raise PermissionError("OPERATOR_AUTHORIZATION_REQUIRED")

    if not hmac.compare_digest(expected, operator_token):
        raise PermissionError("INVALID_OPERATOR_AUTHORIZATION")

    app = create_export_app()

    with app.app_context():

        try:
            verify_fictional_database_identity()

            driver = (
                db.session.connection()
                .connection.driver_connection
            )

            verify_synthetic_outbox_triggers(driver)

            db.session.execute(text("BEGIN IMMEDIATE"))

            for table in (
                "users",
                "elections",
                "candidates",
                "votes",
                "voter_participation",
                "vote_sync_authorizations",
                "vote_sync_queue"
            ):
                count = db.session.execute(
                    text(f"SELECT COUNT(*) FROM {table}")
                ).scalar_one()

                if count != 0:
                    raise PermissionError(
                        "INDEPENDENT_DEMO_DATABASE_REQUIRED"
                    )

            payload = generate_interactive_demo_payload(
                candidate_name
            )

            record = SyntheticResultOutbox(
                serial_number=payload["serial_number"],
                candidate_name=payload["candidate_name"],
                status="pending",
                retry_count=0
            )

            db.session.add(record)
            db.session.commit()

            return payload["serial_number"]

        except Exception:
            db.session.rollback()
            raise

        finally:
            db.session.remove()
            db.engine.dispose()
