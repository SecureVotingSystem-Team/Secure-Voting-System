import os
from pathlib import Path

from flask import current_app
from sqlalchemy.engine import make_url

from app.extensions import db


PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_DATABASE = (
    PROJECT_ROOT / "instance" / "secure_voting.db"
)


def require_main_backup_environment():

    if not current_app.config.get(
        "MAIN_FIREBASE_SYNC_ENABLED", False
    ):
        raise PermissionError("MAIN_SYNC_DISABLED")

    if os.getenv(
        "MAIN_FIREBASE_SYNC_ENABLED", "false"
    ).lower() != "true":
        raise PermissionError("MAIN_SYNC_NOT_AUTHORIZED")

    if current_app.config.get(
        "VOTE_CLOUD_DEMO_ENABLED", False
    ):
        raise PermissionError("DEMO_DATABASE_BLOCKED")

    if os.getenv(
        "VOTE_CLOUD_DEMO_ENABLED", "false"
    ).lower() != "false":
        raise PermissionError("DEMO_ENVIRONMENT_BLOCKED")

    url = make_url(
        current_app.config["SQLALCHEMY_DATABASE_URI"]
    )

    if url.get_backend_name() != "sqlite":
        raise PermissionError("INVALID_DATABASE_TYPE")

    if not url.database or url.query:
        raise PermissionError("INVALID_DATABASE_URL")

    configured = Path(url.database)

    if not configured.is_absolute():
        configured = (
            Path(current_app.instance_path) / configured
        )

    expected = EXPECTED_DATABASE.resolve(strict=True)

    if expected != EXPECTED_DATABASE:
        raise PermissionError("REDIRECTED_DATABASE_BLOCKED")

    if configured.resolve(strict=True) != expected:
        raise PermissionError("UNAUTHORIZED_DATABASE")

    rows = db.session.connection().exec_driver_sql(
        "PRAGMA database_list"
    ).fetchall()

    main_files = [
        row[2] for row in rows if row[1] == "main"
    ]

    if len(main_files) != 1:
        raise PermissionError("INVALID_DATABASE_CONNECTION")

    if Path(main_files[0]).resolve(strict=True) != expected:
        raise PermissionError("DATABASE_CONNECTION_MISMATCH")

    return True
