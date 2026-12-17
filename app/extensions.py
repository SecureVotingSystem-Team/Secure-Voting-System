from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()


# SQLite connection-level integrity protection.

import sqlite3

from sqlalchemy import event
from sqlalchemy.engine import Engine


@event.listens_for(Engine, "connect")
def configure_sqlite_connection(
    dbapi_connection,
    connection_record
):

    if not isinstance(
        dbapi_connection,
        sqlite3.Connection
    ):
        return

    cursor = dbapi_connection.cursor()

    try:

        cursor.execute(
            "PRAGMA foreign_keys = ON"
        )

        cursor.execute(
            "PRAGMA recursive_triggers = ON"
        )

        cursor.execute("PRAGMA foreign_keys")

        if cursor.fetchone()[0] != 1:

            raise RuntimeError(
                "SQLITE_FOREIGN_KEYS_NOT_ENABLED"
            )

        cursor.execute(
            "PRAGMA recursive_triggers"
        )

        if cursor.fetchone()[0] != 1:

            raise RuntimeError(
                "SQLITE_RECURSIVE_TRIGGERS_NOT_ENABLED"
            )

    finally:

        cursor.close()
