"""Isolated database protection guard regression tests."""

import sys
import types
import hashlib
import unittest
import tempfile
import importlib.util

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine, text


ROOT = Path(__file__).resolve().parents[1]

MODULE_NAME = "isolated_database_guard"

extensions_stub = types.ModuleType(
    "app.extensions"
)

extensions_stub.db = SimpleNamespace()

spec = importlib.util.spec_from_file_location(
    MODULE_NAME,
    ROOT / "app" / "services" /
    "sync_database_guard.py"
)

guard = importlib.util.module_from_spec(spec)

with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType(
        "app.services"
    ),

    "app.extensions": extensions_stub,

    MODULE_NAME: guard

}):

    spec.loader.exec_module(guard)


class RecoveryDatabaseGuardTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_database_guard_"
        )

        self.addCleanup(self.temp.cleanup)

        self.database_path = (
            Path(self.temp.name) / "guard_test.db"
        )

        self.engine = create_engine(
            "sqlite:///" +
            self.database_path.as_posix()
        )

        self.addCleanup(self.engine.dispose)

        self.connection = self.engine.connect()

        self.addCleanup(self.connection.close)

        self.connection.exec_driver_sql(
            "PRAGMA foreign_keys=ON"
        )

        self.connection.exec_driver_sql(
            "PRAGMA recursive_triggers=ON"
        )

        self.connection.exec_driver_sql("""
            CREATE TABLE synthetic_records (
                id INTEGER PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        self.connection.exec_driver_sql("""
            CREATE TRIGGER protect_synthetic_record
            BEFORE DELETE ON synthetic_records
            BEGIN
                SELECT RAISE(ABORT, 'PROTECTED');
            END
        """)

        self.connection.commit()

        definition = self.connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE name='protect_synthetic_record'"
            )
        ).scalar_one()

        self.connection.commit()

        self.expected_triggers = {

            "protect_synthetic_record":
                hashlib.sha256(
                    definition.encode("utf-8")
                ).hexdigest()
        }

        fake_db = SimpleNamespace(

            session=SimpleNamespace(

                connection=lambda: self.connection
            )
        )

        patches = (

            patch.object(
                guard,
                "db",
                fake_db
            ),

            patch.object(
                guard,
                "EXPECTED_TRIGGER_SHA256",
                self.expected_triggers
            ),

            patch.object(
                guard,
                "REQUIRED_TRIGGERS",
                frozenset(self.expected_triggers)
            )
        )

        for item in patches:

            item.start()

            self.addCleanup(item.stop)


    def test_valid_database_accepted(self):

        self.assertTrue(
            guard.verify_sync_database_protection()
        )


    def test_foreign_keys_disabled_rejected(self):

        self.connection.exec_driver_sql(
            "PRAGMA foreign_keys=OFF"
        )

        with self.assertRaisesRegex(
            guard.SyncDatabaseProtectionError,
            "FOREIGN_KEY_PROTECTION_DISABLED"
        ):

            guard.verify_sync_database_protection()


    def test_recursive_triggers_disabled_rejected(self):

        self.connection.exec_driver_sql(
            "PRAGMA recursive_triggers=OFF"
        )

        with self.assertRaisesRegex(
            guard.SyncDatabaseProtectionError,
            "RECURSIVE_TRIGGER_PROTECTION_DISABLED"
        ):

            guard.verify_sync_database_protection()


    def test_missing_trigger_rejected(self):

        self.connection.exec_driver_sql(
            "DROP TRIGGER protect_synthetic_record"
        )

        self.connection.commit()

        with self.assertRaisesRegex(
            guard.SyncDatabaseProtectionError,
            "REQUIRED_DATABASE_TRIGGERS_MISSING"
        ):

            guard.verify_sync_database_protection()


    def test_modified_trigger_rejected(self):

        self.connection.exec_driver_sql(
            "DROP TRIGGER protect_synthetic_record"
        )

        self.connection.exec_driver_sql("""
            CREATE TRIGGER protect_synthetic_record
            BEFORE DELETE ON synthetic_records
            BEGIN
                SELECT 1;
            END
        """)

        self.connection.commit()

        with self.assertRaisesRegex(
            guard.SyncDatabaseProtectionError,
            "DATABASE_TRIGGER_DEFINITION_MISMATCH"
        ):

            guard.verify_sync_database_protection()


    def test_incorrect_trigger_hash_rejected(self):

        self.expected_triggers[
            "protect_synthetic_record"
        ] = "0" * 64

        with self.assertRaisesRegex(
            guard.SyncDatabaseProtectionError,
            "DATABASE_TRIGGER_DEFINITION_MISMATCH"
        ):

            guard.verify_sync_database_protection()


    def test_non_sqlite_connection_rejected(self):

        fake_connection = SimpleNamespace(

            dialect=SimpleNamespace(
                name="postgresql"
            )
        )

        fake_db = SimpleNamespace(

            session=SimpleNamespace(

                connection=lambda: fake_connection
            )
        )

        with patch.object(
            guard,
            "db",
            fake_db
        ):

            with self.assertRaisesRegex(
                guard.SyncDatabaseProtectionError,
                "SQLITE_DATABASE_REQUIRED"
            ):

                guard.verify_sync_database_protection()


    def test_database_content_preserved(self):

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertTrue(
            guard.verify_sync_database_protection()
        )

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


    def test_repeated_validation(self):

        for attempt in range(3):

            with self.subTest(attempt=attempt):

                self.assertTrue(
                    guard.verify_sync_database_protection()
                )


if __name__ == "__main__":

    unittest.main(verbosity=2)

