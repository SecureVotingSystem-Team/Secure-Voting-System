"""Isolated read-only recovery payload regression tests."""

import sys
import types
import sqlite3
import hashlib
import unittest
import tempfile
import importlib.util

from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch

import test_recovery_comparison as comparison_tests


ROOT = Path(__file__).resolve().parents[1]

SERVICES = ROOT / "app" / "services"

ACTION = "investigate_firebase_persistence_failure"


def forbidden_operation(*args, **kwargs):

    raise AssertionError(
        "UNEXPECTED_EXTERNAL_OPERATION"
    )


def load_source(name, filename):

    spec = importlib.util.spec_from_file_location(
        name,
        SERVICES / filename
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


encryption_stub = types.ModuleType(
    "app.security.encryption"
)

encryption_stub.decrypt_vote_choice = (
    forbidden_operation
)

ownership_stub = types.ModuleType(
    "app.services.sync_worker_lock"
)

ownership_stub.require_recovery_execution_owner = (
    forbidden_operation
)

readonly_stub = types.ModuleType(
    "app.services.sync_recovery_readonly"
)

readonly_stub.open_recovery_readonly_connection = (
    forbidden_operation
)


with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.security": types.ModuleType(
        "app.security"
    ),

    "app.services": types.ModuleType(
        "app.services"
    ),

    "app.security.encryption":
        encryption_stub,

    "app.services.sync_worker_lock":
        ownership_stub,

    "app.services.sync_recovery_readonly":
        readonly_stub,

    "app.services.digital_result_backup":
        comparison_tests.backup

}):

    resolver = load_source(
        "isolated_readonly_payload",
        "sync_recovery_readonly_payload.py"
    )

    with patch.dict(sys.modules, {

        "app.services.sync_recovery_readonly_payload":
            resolver

    }):

        interface = load_source(
            "isolated_recovery_payload",
            "sync_recovery_payload.py"
        )


class RecoveryReadonlyPayloadTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_recovery_payload_"
        )

        self.addCleanup(self.temp.cleanup)

        self.database_path = (
            Path(self.temp.name) / "payload.db"
        )

        self.driver = sqlite3.connect(
            str(self.database_path)
        )

        self.addCleanup(self.driver.close)

        self.driver.executescript("""
            CREATE TABLE digital_result_queue (
                id INTEGER PRIMARY KEY,
                election_id INTEGER,
                serial_number TEXT,
                status TEXT,
                encrypted_candidate BLOB
            );

            CREATE TABLE demo_elections (
                election_id INTEGER,
                export_authorized INTEGER,
                authorized_by INTEGER,
                authorized_at TEXT
            );

            CREATE TABLE elections (
                id INTEGER PRIMARY KEY,
                title TEXT,
                description TEXT,
                status TEXT,
                start_date TEXT,
                end_date TEXT
            );

            CREATE TABLE votes (
                election_id INTEGER
            );

            CREATE TABLE voter_participation (
                election_id INTEGER
            );

            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                role TEXT
            );

            CREATE TABLE candidates (
                id INTEGER PRIMARY KEY,
                election_id INTEGER,
                name TEXT
            );

            INSERT INTO elections VALUES (
                10,
                'SYNTHETIC DEMONSTRATION',
                'Generated test data only. Not an actual voting election.',
                'closed',
                '2020-01-01T10:00:00',
                '2020-01-01T11:00:00'
            );

            INSERT INTO demo_elections VALUES (
                10,
                1,
                1,
                '2020-01-01T12:00:00'
            );

            INSERT INTO users VALUES (
                1,
                'admin'
            );

            INSERT INTO candidates VALUES
                (101, 10, 'Synthetic Candidate A'),
                (102, 10, 'Synthetic Candidate B'),
                (103, 10, 'Synthetic Candidate C');
        """)

        for queue_id, character, encrypted in (

            (1, "A", b"synthetic-a"),
            (2, "B", b"synthetic-b"),
            (3, "C", b"synthetic-c")

        ):

            self.driver.execute("""
                INSERT INTO digital_result_queue
                VALUES (?, ?, ?, ?, ?)
            """, (

                queue_id,
                10,
                "DEMO_" + character * 64,
                "pending",
                encrypted

            ))

        self.driver.commit()

        self.owner = object()

        patches = (

            patch.object(
                resolver,
                "require_recovery_execution_owner",
                return_value=self.owner
            ),

            patch.object(
                resolver,
                "open_recovery_readonly_connection",
                side_effect=self.open_database
            ),

            patch.object(
                resolver,
                "decrypt_vote_choice",
                side_effect=self.synthetic_decryption
            )
        )

        self.ownership = patches[0].start()

        self.database = patches[1].start()

        self.decryption = patches[2].start()

        for item in patches:

            self.addCleanup(item.stop)


    @contextmanager
    def open_database(self):

        connection = sqlite3.connect(
            self.database_path.as_uri() + "?mode=ro",
            uri=True
        )

        connection.row_factory = sqlite3.Row

        try:

            connection.execute("PRAGMA query_only=ON")

            connection.execute("BEGIN")

            yield connection

        finally:

            try:

                connection.rollback()

            finally:

                connection.close()


    def synthetic_decryption(self, encrypted):

        return {

            b"synthetic-a": 101,

            b"synthetic-b": 102,

            b"synthetic-c": 103

        }[encrypted]


    def change_database(self, statement, parameters=()):

        self.driver.execute(
            statement,
            parameters
        )

        self.driver.commit()


    def resolve(self, queue_id=1):

        return resolver.resolve_readonly_recovery_payload(
            queue_id
        )


    def assert_payload_rejected(self):

        with self.assertRaisesRegex(
            RuntimeError,
            "^RECOVERY_READONLY_PAYLOAD_RESOLUTION_FAILED$"
        ):

            self.resolve()


    def test_valid_synthetic_payload(self):

        self.assertEqual(
            self.resolve(),
            {
                "queue_id": 1,
                "election_id": 10,
                "payload": {
                    "serial_number": "DEMO_" + "A" * 64,
                    "candidate_name": "Synthetic Candidate A"
                }
            }
        )


    def test_all_three_payloads(self):

        for queue_id, character in (
            (1, "A"),
            (2, "B"),
            (3, "C")
        ):

            with self.subTest(queue_id=queue_id):

                result = self.resolve(queue_id)

                self.assertEqual(
                    result["payload"]["candidate_name"],
                    "Synthetic Candidate " + character
                )

                self.assertEqual(
                    result["payload"]["serial_number"],
                    "DEMO_" + character * 64
                )


    def test_invalid_queue_identifiers(self):

        for value in (
            None, True, False, 0, -1, "1", 1.0
        ):

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "INVALID_RECOVERY_IDENTIFIER"
                ):

                    self.resolve(value)

        self.database.assert_not_called()

        self.ownership.assert_not_called()


    def test_missing_queue_record(self):

        self.change_database(
            "DELETE FROM digital_result_queue WHERE id=1"
        )

        self.assert_payload_rejected()


    def test_non_pending_queue_record(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET status='synced' WHERE id=1"
        )

        self.assert_payload_rejected()


    def test_missing_demo_registration(self):

        self.change_database(
            "DELETE FROM demo_elections"
        )

        self.assert_payload_rejected()


    def test_duplicate_demo_registration(self):

        self.change_database(
            "INSERT INTO demo_elections "
            "SELECT * FROM demo_elections"
        )

        self.assert_payload_rejected()


    def test_missing_election(self):

        self.change_database(
            "DELETE FROM elections"
        )

        self.assert_payload_rejected()


    def test_invalid_election_title(self):

        self.change_database(
            "UPDATE elections SET title='Actual Election'"
        )

        self.assert_payload_rejected()


    def test_invalid_election_description(self):

        self.change_database(
            "UPDATE elections SET description='Invalid'"
        )

        self.assert_payload_rejected()


    def test_open_election_rejected(self):

        self.change_database(
            "UPDATE elections SET status='open'"
        )

        self.assert_payload_rejected()


    def test_invalid_election_timestamp(self):

        self.change_database(
            "UPDATE elections SET start_date='INVALID'"
        )

        self.assert_payload_rejected()


    def test_timezone_aware_timestamp(self):

        self.change_database(
            "UPDATE elections "
            "SET start_date='2020-01-01T10:00:00+00:00'"
        )

        self.assert_payload_rejected()


    def test_invalid_election_chronology(self):

        self.change_database(
            "UPDATE elections SET start_date=end_date"
        )

        self.assert_payload_rejected()


    def test_election_not_ended(self):

        self.change_database(
            "UPDATE elections "
            "SET end_date='9999-01-01T00:00:00'"
        )

        self.assert_payload_rejected()


    def test_actual_ballots_rejected(self):

        self.change_database(
            "INSERT INTO votes VALUES (10)"
        )

        self.assert_payload_rejected()

        self.decryption.assert_not_called()


    def test_voter_participation_rejected(self):

        self.change_database(
            "INSERT INTO voter_participation VALUES (10)"
        )

        self.assert_payload_rejected()

        self.decryption.assert_not_called()


    def test_missing_export_authorization(self):

        self.change_database(
            "UPDATE demo_elections "
            "SET export_authorized=0"
        )

        self.assert_payload_rejected()


    def test_invalid_authorizer_identifier(self):

        self.change_database(
            "UPDATE demo_elections SET authorized_by=0"
        )

        self.assert_payload_rejected()


    def test_missing_authorizer(self):

        self.change_database(
            "DELETE FROM users"
        )

        self.assert_payload_rejected()


    def test_non_admin_authorizer(self):

        self.change_database(
            "UPDATE users SET role='voter'"
        )

        self.assert_payload_rejected()


    def test_authorization_before_election_end(self):

        self.change_database(
            "UPDATE demo_elections "
            "SET authorized_at='2020-01-01T10:30:00'"
        )

        self.assert_payload_rejected()


    def test_future_authorization_rejected(self):

        self.change_database(
            "UPDATE demo_elections "
            "SET authorized_at='9999-01-01T00:00:00'"
        )

        self.assert_payload_rejected()


    def test_missing_candidate(self):

        self.change_database(
            "DELETE FROM candidates WHERE id=103"
        )

        self.assert_payload_rejected()


    def test_invalid_candidate_name(self):

        self.change_database(
            "UPDATE candidates "
            "SET name='Actual Candidate' WHERE id=103"
        )

        self.assert_payload_rejected()


    def test_extra_candidate_rejected(self):

        self.change_database(
            "INSERT INTO candidates VALUES "
            "(104, 10, 'Extra Candidate')"
        )

        self.assert_payload_rejected()


    def test_incomplete_queue_batch(self):

        self.change_database(
            "DELETE FROM digital_result_queue WHERE id=3"
        )

        self.assert_payload_rejected()


    def test_extra_queue_record(self):

        self.change_database(
            "INSERT INTO digital_result_queue "
            "VALUES (?, ?, ?, ?, ?)",
            (
                4,
                10,
                "DEMO_" + "D" * 64,
                "pending",
                b"synthetic-a"
            )
        )

        self.assert_payload_rejected()


    def test_empty_encrypted_candidate(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET encrypted_candidate=? WHERE id=1",
            (b"",)
        )

        self.assert_payload_rejected()


    def test_non_binary_encrypted_candidate(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET encrypted_candidate='INVALID' WHERE id=1"
        )

        self.assert_payload_rejected()


    def test_decryption_failure_sanitized(self):

        self.decryption.side_effect = RuntimeError(
            "SYNTHETIC_DECRYPTION_ERROR"
        )

        self.assert_payload_rejected()


    def test_unknown_decrypted_candidate(self):

        self.decryption.side_effect = None

        self.decryption.return_value = 999

        self.assert_payload_rejected()


    def test_invalid_decrypted_candidate_type(self):

        self.decryption.side_effect = None

        self.decryption.return_value = "101"

        self.assert_payload_rejected()


    def test_invalid_synthetic_serial(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET serial_number='ACTUAL_SERIAL' WHERE id=1"
        )

        self.assert_payload_rejected()


    def test_duplicate_synthetic_serial(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET serial_number=? WHERE id=2",
            ("DEMO_" + "A" * 64,)
        )

        self.assert_payload_rejected()


    def test_invalid_result_distribution(self):

        self.change_database(
            "UPDATE digital_result_queue "
            "SET encrypted_candidate=? WHERE id=3",
            (b"synthetic-a",)
        )

        self.assert_payload_rejected()


    def test_missing_ownership_rejected(self):

        self.ownership.side_effect = PermissionError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

        with self.assertRaises(PermissionError):

            self.resolve()

        self.database.assert_not_called()

        self.decryption.assert_not_called()


    def test_changed_ownership_rejected(self):

        self.ownership.side_effect = [
            self.owner,
            object()
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_OWNERSHIP_CHANGED"
        ):

            self.resolve()


    def test_ownership_checked_twice(self):

        self.resolve()

        self.assertEqual(
            self.ownership.call_count,
            2
        )

        for call in self.ownership.call_args_list:

            self.assertEqual(
                call.args,
                (ACTION,)
            )


    def test_database_failure_sanitized(self):

        self.database.side_effect = RuntimeError(
            "SYNTHETIC_INTERNAL_DATABASE_ERROR"
        )

        self.assert_payload_rejected()


    def test_database_content_preserved(self):

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.resolve()

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


    def test_public_interface_valid_payload(self):

        self.assertEqual(
            interface.resolve_recovery_payload(1),
            self.resolve(1)
        )


    def test_public_interface_invalid_identifier(self):

        for value in (
            None, True, False, 0, -1, "1", 1.0
        ):

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "INVALID_QUEUE_ID"
                ):

                    interface.resolve_recovery_payload(value)


    def test_public_interface_sanitized_failure(self):

        self.change_database(
            "DELETE FROM demo_elections"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "^RECOVERY_PAYLOAD_RESOLUTION_FAILED$"
        ):

            interface.resolve_recovery_payload(1)


    def test_public_interface_ownership_rejection(self):

        self.ownership.side_effect = PermissionError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        ):

            interface.resolve_recovery_payload(1)


if __name__ == "__main__":

    unittest.main(verbosity=2)

