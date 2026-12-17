import os
import sqlite3

from pathlib import Path

from app.extensions import db

from app.services.vote_sync_database_guard import (
    verify_vote_sync_triggers
)

from app.services.sync_database_guard import (
    verify_sync_database_protection
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_DEMO_DATABASE = (
    PROJECT_ROOT
    / "instance"
    / "vote_cloud_demo"
    / "fictional_voting.db"
)

FICTIONAL_ELECTION_TITLE = (
    "FICTIONAL CLOUD VOTING DEMO"
)


def vote_cloud_demo_enabled():

    return (
        os.getenv(
            "VOTE_CLOUD_DEMO_ENABLED", "false"
        ).lower() == "true"
    )


def require_vote_cloud_demo_environment():

    if not vote_cloud_demo_enabled():
        raise PermissionError(
            "VOTE_CLOUD_DEMO_DISABLED"
        )

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() != "false":

        raise PermissionError(
            "EXISTING_SYNC_MUST_REMAIN_DISABLED"
        )

    if os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() != "true":

        raise PermissionError(
            "SYNTHETIC_ONLY_MODE_REQUIRED"
        )

    return verify_fictional_database_identity()


def verify_fictional_database_identity():

    engine = db.engine

    if engine.dialect.name != "sqlite":
        raise PermissionError(
            "SQLITE_DATABASE_REQUIRED"
        )

    database = engine.url.database

    if not database or database == ":memory:":
        raise PermissionError(
            "FILE_DATABASE_REQUIRED"
        )

    if engine.url.query:
        raise PermissionError(
            "UNSUPPORTED_DATABASE_CONFIGURATION"
        )

    configured = Path(database)

    if not configured.is_absolute():
        raise PermissionError(
            "ABSOLUTE_DATABASE_PATH_REQUIRED"
        )

    expected = EXPECTED_DEMO_DATABASE

    if expected.is_symlink():
        raise PermissionError(
            "DEMO_DATABASE_SYMLINK_REJECTED"
        )

    if not expected.is_file():
        raise PermissionError(
            "DEMO_DATABASE_NOT_FOUND"
        )

    if configured.resolve(strict=True) != expected.resolve(strict=True):
        raise PermissionError(
            "NON_DEMONSTRATION_DATABASE_REJECTED"
        )

    original = (
        PROJECT_ROOT
        / "instance"
        / "secure_voting.db"
    )

    if original.exists() and expected.samefile(original):
        raise PermissionError(
            "ORIGINAL_DATABASE_REJECTED"
        )

    verify_sync_database_protection()

    connection = db.session.connection()

    driver = connection.connection.driver_connection

    if not isinstance(driver, sqlite3.Connection):
        raise PermissionError(
            "INVALID_DATABASE_CONNECTION"
        )

    databases = driver.execute(
        "PRAGMA database_list"
    ).fetchall()

    main = [
        row[2]
        for row in databases
        if row[1] == "main"
    ]

    if len(main) != 1 or not main[0]:
        raise PermissionError(
            "DATABASE_IDENTITY_UNAVAILABLE"
        )

    if Path(main[0]).resolve(strict=True) != expected.resolve(strict=True):
        raise PermissionError(
            "DATABASE_CONNECTION_MISMATCH"
        )

    verify_vote_sync_triggers(driver)

    return True
