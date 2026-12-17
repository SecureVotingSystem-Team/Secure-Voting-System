"""Internal read-only SQLite connections for recovery evidence."""

import sqlite3
import hashlib

from pathlib import Path
from contextlib import contextmanager

from app.extensions import db

from app.services.sync_database_guard import (
    EXPECTED_TRIGGER_SHA256
)


def require_clean_recovery_session():
    """Reject pending changes and active SQLite transactions."""

    session = db.session()

    if not session.is_active:
        raise PermissionError(
            "RECOVERY_SESSION_INACTIVE"
        )

    if session.new or session.dirty or session.deleted:
        raise PermissionError(
            "RECOVERY_SESSION_NOT_CLEAN"
        )

    with session.no_autoflush:

        connection = session.connection()

        if connection.dialect.name != "sqlite":
            raise PermissionError(
                "RECOVERY_SQLITE_REQUIRED"
            )

        driver = connection.connection.driver_connection

        if not isinstance(driver, sqlite3.Connection):
            raise PermissionError(
                "RECOVERY_SQLITE_CONNECTION_REQUIRED"
            )

        if driver.in_transaction:
            raise PermissionError(
                "RECOVERY_ACTIVE_DATABASE_TRANSACTION"
            )

    return True


def resolve_recovery_database_path():

    engine = db.engine

    if engine.dialect.name != "sqlite":
        raise RuntimeError(
            "RECOVERY_SQLITE_REQUIRED"
        )

    database = engine.url.database

    if not database or database == ":memory:":
        raise RuntimeError(
            "RECOVERY_FILE_DATABASE_REQUIRED"
        )

    if engine.url.query:
        raise RuntimeError(
            "RECOVERY_UNSUPPORTED_DATABASE_CONFIGURATION"
        )

    path = Path(database)

    if not path.is_absolute():
        raise RuntimeError(
            "RECOVERY_ABSOLUTE_DATABASE_PATH_REQUIRED"
        )

    resolved = path.resolve(strict=True)

    if not resolved.is_file():
        raise RuntimeError(
            "RECOVERY_DATABASE_FILE_REQUIRED"
        )

    return resolved


def verify_readonly_database_protection(connection):

    if connection.execute(
        "PRAGMA query_only"
    ).fetchone()[0] != 1:

        raise RuntimeError(
            "RECOVERY_QUERY_ONLY_REQUIRED"
        )

    if connection.execute(
        "PRAGMA foreign_keys"
    ).fetchone()[0] != 1:

        raise RuntimeError(
            "RECOVERY_FOREIGN_KEYS_REQUIRED"
        )

    if connection.execute(
        "PRAGMA recursive_triggers"
    ).fetchone()[0] != 1:

        raise RuntimeError(
            "RECOVERY_RECURSIVE_TRIGGERS_REQUIRED"
        )

    triggers = dict(
        connection.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='trigger'"
        ).fetchall()
    )

    for name, expected in EXPECTED_TRIGGER_SHA256.items():

        definition = triggers.get(name)

        if type(definition) is not str:
            raise RuntimeError(
                "RECOVERY_TRIGGER_MISSING"
            )

        actual = hashlib.sha256(
            definition.encode("utf-8")
        ).hexdigest()

        if actual != expected:
            raise RuntimeError(
                "RECOVERY_TRIGGER_DEFINITION_MISMATCH"
            )

    return True


@contextmanager
def open_recovery_readonly_connection():
    """Open fresh committed evidence without changing application data."""

    require_clean_recovery_session()

    connection = None

    try:

        path = resolve_recovery_database_path()

        connection = sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True,
            timeout=5
        )

        connection.row_factory = sqlite3.Row

        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA recursive_triggers=ON")
        connection.execute("PRAGMA query_only=ON")

        connection.execute("BEGIN")

        verify_readonly_database_protection(connection)

    except Exception:

        if connection is not None:
            connection.close()

        raise RuntimeError(
            "RECOVERY_READONLY_CONNECTION_FAILED"
        ) from None

    try:

        yield connection

    finally:

        try:
            connection.rollback()
        finally:
            connection.close()
