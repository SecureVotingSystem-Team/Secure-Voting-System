"""Isolated read-only recovery database regression tests."""

import sys
import types
import sqlite3
import hashlib
import unittest
import tempfile
import importlib.util

from pathlib import Path
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]

MODULE_NAME = "isolated_recovery_readonly"

db_stub = SimpleNamespace()

extensions_stub = types.ModuleType(
    "app.extensions"
)

extensions_stub.db = db_stub

guard_stub = types.ModuleType(
    "app.services.sync_database_guard"
)

guard_stub.EXPECTED_TRIGGER_SHA256 = {}

spec = importlib.util.spec_from_file_location(
    MODULE_NAME,
    ROOT / "app" / "services" /
    "sync_recovery_readonly.py"
)

readonly = importlib.util.module_from_spec(spec)

with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType(
        "app.services"
    ),

    "app.extensions": extensions_stub,

    "app.services.sync_database_guard":
        guard_stub,

    MODULE_NAME: readonly

}):

    spec.loader.exec_module(readonly)


class RecoveryReadonlyTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_recovery_database_"
        )

        self.addCleanup(self.temp.cleanup)

        self.database_path = (
            Path(self.temp.name) / "synthetic.db"
        )

        self.driver = sqlite3.connect(
            str(self.database_path)
        )

        self.addCleanup(self.driver.close)

        self.driver.executescript("""
            CREATE TABLE synthetic_records (
                id INTEGER PRIMARY KEY,
                value TEXT NOT NULL
            );

            INSERT INTO synthetic_records
            VALUES (1, 'SYNTHETIC_ONLY');

            CREATE TRIGGER protect_synthetic_record
            BEFORE DELETE ON synthetic_records
            BEGIN
                SELECT RAISE(ABORT, 'PROTECTED');
            END;
        """)

        self.driver.commit()

        definition = self.driver.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE name='protect_synthetic_record'"
        ).fetchone()[0]

        expected_hash = hashlib.sha256(
            definition.encode("utf-8")
        ).hexdigest()

        self.expected_triggers = {
            "protect_synthetic_record": expected_hash
        }

        self.session = SimpleNamespace(
            is_active=True,
            new=set(),
            dirty=set(),
            deleted=set(),
            no_autoflush=nullcontext(),
            connection=lambda: SimpleNamespace(
                dialect=SimpleNamespace(
                    name="sqlite"
                ),
                connection=SimpleNamespace(
                    driver_connection=self.driver
                )
            )
        )

        self.engine = SimpleNamespace(
            dialect=SimpleNamespace(
                name="sqlite"
            ),
            url=SimpleNamespace(
                database=str(self.database_path),
                query={}
            )
        )

        fake_db = SimpleNamespace(
            session=lambda: self.session,
            engine=self.engine
        )

        patches = (
            patch.object(
                readonly,
                "db",
                fake_db
            ),
            patch.object(
                readonly,
                "EXPECTED_TRIGGER_SHA256",
                self.expected_triggers
            )
        )

        for item in patches:

            item.start()

            self.addCleanup(item.stop)


    def test_clean_session_accepted(self):

        self.assertTrue(
            readonly.require_clean_recovery_session()
        )


    def test_inactive_session_rejected(self):

        self.session.is_active = False

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_SESSION_INACTIVE"
        ):

            readonly.require_clean_recovery_session()


    def test_pending_session_changes_rejected(self):

        for attribute in ("new", "dirty", "deleted"):

            with self.subTest(attribute=attribute):

                setattr(
                    self.session,
                    attribute,
                    {object()}
                )

                try:

                    with self.assertRaisesRegex(
                        PermissionError,
                        "RECOVERY_SESSION_NOT_CLEAN"
                    ):

                        readonly.require_clean_recovery_session()

                finally:

                    setattr(
                        self.session,
                        attribute,
                        set()
                    )


    def test_active_transaction_rejected(self):

        self.driver.execute("BEGIN")

        try:

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_ACTIVE_DATABASE_TRANSACTION"
            ):

                readonly.require_clean_recovery_session()

        finally:

            self.driver.rollback()


    def test_valid_database_path(self):

        self.assertEqual(
            readonly.resolve_recovery_database_path(),
            self.database_path.resolve()
        )


    def test_memory_database_rejected(self):

        self.engine.url.database = ":memory:"

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_FILE_DATABASE_REQUIRED"
        ):

            readonly.resolve_recovery_database_path()


    def test_relative_database_path_rejected(self):

        self.engine.url.database = "synthetic.db"

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_ABSOLUTE_DATABASE_PATH_REQUIRED"
        ):

            readonly.resolve_recovery_database_path()


    def test_database_query_configuration_rejected(self):

        self.engine.url.query = {
            "mode": "rw"
        }

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_UNSUPPORTED_DATABASE_CONFIGURATION"
        ):

            readonly.resolve_recovery_database_path()


    def test_non_sqlite_database_rejected(self):

        self.engine.dialect.name = "postgresql"

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_SQLITE_REQUIRED"
        ):

            readonly.resolve_recovery_database_path()


    def test_readonly_connection(self):

        with readonly.open_recovery_readonly_connection() as connection:

            row = connection.execute(
                "SELECT value FROM synthetic_records "
                "WHERE id=1"
            ).fetchone()

            self.assertEqual(
                row["value"],
                "SYNTHETIC_ONLY"
            )


    def test_security_pragmas_enabled(self):

        with readonly.open_recovery_readonly_connection() as connection:

            for pragma in (
                "query_only",
                "foreign_keys",
                "recursive_triggers"
            ):

                with self.subTest(pragma=pragma):

                    value = connection.execute(
                        f"PRAGMA {pragma}"
                    ).fetchone()[0]

                    self.assertEqual(value, 1)


    def test_insert_rejected(self):

        with readonly.open_recovery_readonly_connection() as connection:

            with self.assertRaisesRegex(
                sqlite3.OperationalError,
                "readonly"
            ):

                connection.execute(
                    "INSERT INTO synthetic_records "
                    "VALUES (2, 'UNAUTHORIZED')"
                )


    def test_update_rejected(self):

        with readonly.open_recovery_readonly_connection() as connection:

            with self.assertRaisesRegex(
                sqlite3.OperationalError,
                "readonly"
            ):

                connection.execute(
                    "UPDATE synthetic_records "
                    "SET value='UNAUTHORIZED'"
                )


    def test_delete_rejected(self):

        with readonly.open_recovery_readonly_connection() as connection:

            with self.assertRaisesRegex(
                sqlite3.OperationalError,
                "readonly"
            ):

                connection.execute(
                    "DELETE FROM synthetic_records"
                )


    def test_schema_modification_rejected(self):

        with readonly.open_recovery_readonly_connection() as connection:

            with self.assertRaisesRegex(
                sqlite3.OperationalError,
                "readonly"
            ):

                connection.execute(
                    "DROP TABLE synthetic_records"
                )


    def test_query_only_disabled_still_readonly(self):

        with readonly.open_recovery_readonly_connection() as connection:

            connection.execute(
                "PRAGMA query_only=OFF"
            )

            with self.assertRaisesRegex(
                sqlite3.OperationalError,
                "readonly"
            ):

                connection.execute(
                    "INSERT INTO synthetic_records "
                    "VALUES (2, 'UNAUTHORIZED')"
                )


    def test_missing_trigger_rejected(self):

        self.driver.execute(
            "DROP TRIGGER protect_synthetic_record"
        )

        self.driver.commit()

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_READONLY_CONNECTION_FAILED"
        ):

            with readonly.open_recovery_readonly_connection():

                self.fail(
                    "UNPROTECTED_DATABASE_ACCEPTED"
                )


    def test_modified_trigger_rejected(self):

        self.driver.executescript("""
            DROP TRIGGER protect_synthetic_record;

            CREATE TRIGGER protect_synthetic_record
            BEFORE DELETE ON synthetic_records
            BEGIN
                SELECT 1;
            END;
        """)

        self.driver.commit()

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_READONLY_CONNECTION_FAILED"
        ):

            with readonly.open_recovery_readonly_connection():

                self.fail(
                    "MODIFIED_TRIGGER_ACCEPTED"
                )


    def test_connection_closed_after_success(self):

        with readonly.open_recovery_readonly_connection() as connection:

            connection.execute("SELECT 1")

        with self.assertRaises(
            sqlite3.ProgrammingError
        ):

            connection.execute("SELECT 1")


    def test_connection_closed_after_exception(self):

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_TEST_EXCEPTION"
        ):

            with readonly.open_recovery_readonly_connection() as connection:

                raise RuntimeError(
                    "SYNTHETIC_TEST_EXCEPTION"
                )

        with self.assertRaises(
            sqlite3.ProgrammingError
        ):

            connection.execute("SELECT 1")


    def test_database_content_preserved(self):

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        with readonly.open_recovery_readonly_connection() as connection:

            connection.execute(
                "SELECT * FROM synthetic_records"
            ).fetchall()

            with self.assertRaises(
                sqlite3.OperationalError
            ):

                connection.execute(
                    "UPDATE synthetic_records "
                    "SET value='UNAUTHORIZED'"
                )

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


if __name__ == "__main__":

    unittest.main(verbosity=2)

