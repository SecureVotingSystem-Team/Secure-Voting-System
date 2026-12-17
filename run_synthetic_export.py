import argparse
import os

from flask import Flask
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from app.extensions import db

from app.services.vote_sync_security import (
    EXPECTED_DEMO_DATABASE,
    verify_fictional_database_identity
)

from app.services.synthetic_outbox_guard import (
    verify_synthetic_outbox_triggers
)

from app.models import SyntheticResultOutbox


def create_export_app():

    app = Flask("synthetic_export")

    app.config.update(
        SQLALCHEMY_DATABASE_URI=URL.create(
            "sqlite",
            database=str(EXPECTED_DEMO_DATABASE)
        ),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={
            "poolclass": NullPool
        }
    )

    db.init_app(app)

    return app


def inspect_readiness(app):

    with app.app_context():

        try:

            verify_fictional_database_identity()

            driver = (
                db.session.connection()
                .connection.driver_connection
            )

            verify_synthetic_outbox_triggers(driver)

            print("Fictional database: VERIFIED")
            print("Protection triggers: VERIFIED")

            print(
                "Pending records:",
                SyntheticResultOutbox.query.filter_by(
                    status="pending"
                ).count()
            )

            print(
                "Synced records:",
                SyntheticResultOutbox.query.filter_by(
                    status="synced"
                ).count()
            )

            print(
                "Failed records:",
                SyntheticResultOutbox.query.filter_by(
                    status="failed"
                ).count()
            )

            print("Firebase requests: NONE")
            print("READINESS CHECK COMPLETED")

        finally:

            db.session.rollback()
            db.session.remove()
            db.engine.dispose()


def main():

    parser = argparse.ArgumentParser(
        description="Independent fictional result exporter"
    )

    parser.add_argument(
        "--check",
        action="store_true"
    )

    parser.parse_args()

    required_flags = {
        "FIREBASE_SYNC_ENABLED": "false",
        "FIREBASE_DEMO_ONLY": "true",
        "VOTE_CLOUD_DEMO_ENABLED": "false",
        "SYNTHETIC_EXPORT_ENABLED": "false"
    }

    for name, expected in required_flags.items():

        if os.getenv(name, "false").lower() != expected:

            raise PermissionError(
                f"UNEXPECTED_ENVIRONMENT_FLAG: {name}"
            )

    app = create_export_app()

    inspect_readiness(app)


if __name__ == "__main__":
    main()
