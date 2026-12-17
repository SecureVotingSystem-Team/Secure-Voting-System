"""Isolated local recovery evidence regression tests."""

import sys
import types
import sqlite3
import hashlib
import unittest
import tempfile
import importlib.util
import ast

from pathlib import Path
from datetime import datetime
from contextlib import contextmanager
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]

SERVICES = ROOT / "app" / "services"

ACTION = "investigate_firebase_persistence_failure"

TIMESTAMP = "2026-01-01T10:00:00"


def load_source(name, filename):

    spec = importlib.util.spec_from_file_location(
        name,
        SERVICES / filename
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


def forbidden_operation(*args, **kwargs):

    raise AssertionError(
        "UNEXPECTED_EXTERNAL_OPERATION"
    )


# Read the retry limit without importing the application.

queue_tree = ast.parse(
    (SERVICES / "sync_queue_state.py").read_text(
        encoding="utf-8-sig"
    )
)

retry_limits = []

for node in queue_tree.body:

    if isinstance(node, ast.Assign):

        for target in node.targets:

            if (
                isinstance(target, ast.Name)
                and target.id == "MAX_RETRY_COUNT"
            ):

                retry_limits.append(
                    ast.literal_eval(node.value)
                )

if (
    len(retry_limits) != 1
    or type(retry_limits[0]) is not int
    or retry_limits[0] < 1
):

    raise RuntimeError(
        "RETRY_LIMIT_INSPECTION_REQUIRED"
    )

MAX_RETRY_COUNT = retry_limits[0]


retry_policy = load_source(
    "isolated_evidence_retry_policy",
    "sync_retry_policy.py"
)

app_stub = types.ModuleType("app")

services_stub = types.ModuleType("app.services")

models_stub = types.ModuleType("app.models")

models_stub.DigitalResultQueue = object()

latch_stub = types.ModuleType(
    "app.services.sync_failure_latch"
)

latch_stub.get_failure_latch_reason = (
    forbidden_operation
)

services_stub.sync_failure_latch = latch_stub

guard_stub = types.ModuleType(
    "app.services.sync_database_guard"
)

guard_stub.verify_sync_database_protection = (
    forbidden_operation
)

queue_stub = types.ModuleType(
    "app.services.sync_queue_state"
)

queue_stub.MAX_RETRY_COUNT = MAX_RETRY_COUNT

readonly_stub = types.ModuleType(
    "app.services.sync_recovery_readonly"
)

readonly_stub.open_recovery_readonly_connection = (
    forbidden_operation
)

ownership_stub = types.ModuleType(
    "app.services.sync_worker_lock"
)

ownership_stub.require_recovery_execution_owner = (
    forbidden_operation
)


dependencies = {

    "app": app_stub,

    "app.services": services_stub,

    "app.models": models_stub,

    "app.services.sync_failure_latch":
        latch_stub,

    "app.services.sync_database_guard":
        guard_stub,

    "app.services.sync_queue_state":
        queue_stub,

    "app.services.sync_retry_policy":
        retry_policy,

    "app.services.sync_recovery_readonly":
        readonly_stub,

    "app.services.sync_worker_lock":
        ownership_stub
}


with patch.dict(sys.modules, dependencies):

    pause_guard = load_source(
        "isolated_evidence_pause_guard",
        "sync_pause_guard.py"
    )

    with patch.dict(sys.modules, {

        "app.services.sync_pause_guard":
            pause_guard

    }):

        evidence = load_source(
            "isolated_local_recovery_evidence",
            "sync_recovery_evidence.py"
        )


class RecoveryEvidenceTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_recovery_evidence_"
        )

        self.addCleanup(self.temp.cleanup)

        self.database_path = (
            Path(self.temp.name) / "evidence.db"
        )

        self.driver = sqlite3.connect(
            str(self.database_path)
        )

        self.addCleanup(self.driver.close)

        self.driver.execute("""
            CREATE TABLE digital_result_queue (
                id INTEGER PRIMARY KEY,
                status TEXT,
                retry_count INTEGER,
                synced_at TEXT,
                next_retry_at TEXT,
                last_error TEXT
            )
        """)

        self.driver.commit()

        self.owner = object()

        patches = (

            patch.object(
                evidence,
                "require_recovery_execution_owner",
                return_value=self.owner
            ),

            patch.object(
                evidence,
                "get_failure_latch_reason",
                return_value=None
            ),

            patch.object(
                evidence,
                "open_recovery_readonly_connection",
                side_effect=self.open_database
            )
        )

        self.ownership = patches[0].start()

        self.marker = patches[1].start()

        self.database = patches[2].start()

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

            yield connection

        finally:

            connection.close()


    def add_record(
        self,
        status="pending",
        retry_count=0,
        synced_at=None,
        next_retry_at=None,
        last_error=None
    ):

        self.driver.execute("""
            INSERT INTO digital_result_queue (
                status,
                retry_count,
                synced_at,
                next_retry_at,
                last_error
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            status,
            retry_count,
            synced_at,
            next_retry_at,
            last_error
        ))

        self.driver.commit()


    def inspect(self):

        return evidence.inspect_local_recovery_evidence()


    def test_empty_queue(self):

        result = self.inspect()

        self.assertEqual(result["status"], "INSPECTED")

        self.assertEqual(result["queue_total"], 0)

        self.assertEqual(result["metadata_issues"], {})

        self.assertFalse(
            result["investigation_required"]
        )


    def test_valid_pending_record(self):

        self.add_record()

        result = self.inspect()

        self.assertEqual(
            result["queue_counts"]["pending"], 1
        )

        self.assertEqual(result["metadata_issues"], {})


    def test_valid_synced_record(self):

        self.add_record(
            status="synced",
            synced_at=TIMESTAMP
        )

        result = self.inspect()

        self.assertEqual(
            result["queue_counts"]["synced"], 1
        )

        self.assertEqual(result["metadata_issues"], {})


    def test_valid_retry_record(self):

        self.add_record(
            retry_count=1,
            next_retry_at=TIMESTAMP,
            last_error="NETWORK_UNAVAILABLE"
        )

        result = self.inspect()

        self.assertEqual(result["metadata_issues"], {})

        self.assertFalse(
            result["investigation_required"]
        )


    def test_failed_record_detected(self):

        self.add_record(status="failed")

        result = self.inspect()

        self.assertEqual(
            result["queue_counts"]["failed"], 1
        )

        self.assertEqual(
            result["metadata_issues"],
            {"UNRESOLVED_FAILED_QUEUE_RECORD": 1}
        )

        self.assertTrue(
            result["investigation_required"]
        )


    def test_invalid_status_detected(self):

        self.add_record(status="unknown")

        result = self.inspect()

        self.assertEqual(
            result["queue_counts"]["invalid"], 1
        )

        self.assertEqual(
            result["metadata_issues"],
            {"INVALID_QUEUE_STATUS": 1}
        )


    def test_invalid_retry_count_detected(self):

        for count in (-1, MAX_RETRY_COUNT + 1):

            self.add_record(retry_count=count)

        result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"INVALID_PENDING_RETRY_STATE": 2}
        )


    def test_invalid_pending_timestamp(self):

        self.add_record(
            synced_at=TIMESTAMP
        )

        result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"INVALID_PENDING_RETRY_STATE": 1}
        )


    def test_invalid_synced_timestamp(self):

        self.add_record(
            status="synced",
            synced_at="INVALID_TIMESTAMP"
        )

        result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"INVALID_SYNCED_QUEUE_STATE": 1}
        )


    def test_timezone_aware_timestamp_rejected(self):

        self.add_record(
            status="synced",
            synced_at=TIMESTAMP + "+00:00"
        )

        result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"INVALID_SYNCED_QUEUE_STATE": 1}
        )


    def test_blocked_record_detected(self):

        self.add_record(
            retry_count=1,
            last_error="NONRETRYABLE_TEST_ERROR"
        )

        result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"UNRESOLVED_BLOCKED_QUEUE_RECORD": 1}
        )


    def test_marker_absent(self):

        result = self.inspect()

        self.assertEqual(
            result["marker_status"], "ABSENT"
        )


    def test_marker_present(self):

        self.marker.return_value = (
            "UNRESOLVED_SYNC_FAILURE_LATCH"
        )

        result = self.inspect()

        self.assertEqual(
            result["marker_status"], "PRESENT"
        )

        self.assertTrue(
            result["investigation_required"]
        )


    def test_marker_unavailable(self):

        self.marker.return_value = (
            "SYNC_FAILURE_LATCH_UNAVAILABLE"
        )

        result = self.inspect()

        self.assertEqual(
            result["marker_status"], "UNAVAILABLE"
        )

        self.assertTrue(
            result["investigation_required"]
        )


    def test_missing_ownership_rejected(self):

        self.ownership.side_effect = PermissionError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

        with self.assertRaises(PermissionError):

            self.inspect()

        self.database.assert_not_called()

        self.marker.assert_not_called()


    def test_changed_ownership_rejected(self):

        self.ownership.side_effect = [
            self.owner,
            object()
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_OWNERSHIP_CHANGED"
        ):

            self.inspect()


    def test_ownership_checked_twice(self):

        self.inspect()

        self.assertEqual(
            self.ownership.call_count, 2
        )

        for call in self.ownership.call_args_list:

            self.assertEqual(
                call.args, (ACTION,)
            )


    def test_database_failure_sanitized(self):

        self.database.side_effect = RuntimeError(
            "SYNTHETIC_INTERNAL_DATABASE_ERROR"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "^LOCAL_RECOVERY_EVIDENCE_INSPECTION_FAILED$"
        ):

            self.inspect()


    def test_unknown_metadata_issue_classified(self):

        self.add_record()

        with patch.object(
            evidence,
            "validate_queue_metadata",
            return_value="UNKNOWN_SYNTHETIC_ISSUE"
        ):

            result = self.inspect()

        self.assertEqual(
            result["metadata_issues"],
            {"UNKNOWN_QUEUE_METADATA_ISSUE": 1}
        )


    def test_all_authorization_flags_disabled(self):

        result = self.inspect()

        for field in (

            "marker_record_attribution_verified",
            "remote_outcome_verified",
            "synthetic_payloads_verified",
            "recovery_authorized",
            "resume_authorized"

        ):

            with self.subTest(field=field):

                self.assertIs(result[field], False)

        self.assertIs(result["read_only"], True)


    def test_mixed_queue_classification(self):

        self.add_record()

        self.add_record(
            status="synced",
            synced_at=TIMESTAMP
        )

        self.add_record(status="failed")

        self.add_record(status="unknown")

        result = self.inspect()

        self.assertEqual(result["queue_total"], 4)

        self.assertEqual(
            result["queue_counts"],
            {
                "pending": 1,
                "synced": 1,
                "failed": 1,
                "invalid": 1
            }
        )

        self.assertEqual(
            result["metadata_issues"],
            {
                "UNRESOLVED_FAILED_QUEUE_RECORD": 1,
                "INVALID_QUEUE_STATUS": 1
            }
        )


    def test_timestamp_parsing(self):

        self.assertIsNone(
            evidence.parse_evidence_timestamp(None)
        )

        self.assertEqual(
            evidence.parse_evidence_timestamp(TIMESTAMP),
            datetime.fromisoformat(TIMESTAMP)
        )

        self.assertEqual(
            evidence.parse_evidence_timestamp("INVALID"),
            "INVALID"
        )

        self.assertEqual(
            evidence.parse_evidence_timestamp(123),
            123
        )


    def test_database_content_preserved(self):

        self.add_record()

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.inspect()

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


if __name__ == "__main__":

    unittest.main(verbosity=2)

