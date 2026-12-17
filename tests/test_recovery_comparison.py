"""Isolated synthetic cloud comparison regression tests."""

import sys
import types
import unittest
import importlib.util

from pathlib import Path
from copy import deepcopy
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_source(name, path):

    spec = importlib.util.spec_from_file_location(
        name, path
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


# Block real Firebase initialization.
firebase_stub = types.ModuleType(
    "app.services.firebase_rest"
)

firebase_stub.EXPECTED_PROJECT = "isolated-test-project"


class ForbiddenFirebaseClient:

    def __init__(self, *args, **kwargs):

        raise AssertionError(
            "ACTUAL_FIREBASE_INITIALIZATION_FORBIDDEN"
        )


firebase_stub.FirebaseRESTClient = ForbiddenFirebaseClient


# Block actual database protection operations.
database_stub = types.ModuleType(
    "app.services.sync_database_guard"
)


class DatabaseProtectionError(RuntimeError):

    pass


def forbidden_database_operation(*args, **kwargs):

    raise AssertionError(
        "ACTUAL_DATABASE_OPERATION_FORBIDDEN"
    )


database_stub.SyncDatabaseProtectionError = (
    DatabaseProtectionError
)

database_stub.verify_sync_database_protection = (
    forbidden_database_operation
)


with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType("app.services"),

    "app.services.firebase_rest": firebase_stub,

    "app.services.sync_database_guard": database_stub

}):

    backup = load_source(
        "isolated_digital_result_backup",
        ROOT / "app" / "services" /
        "digital_result_backup.py"
    )

    with patch.dict(sys.modules, {

        "app.services.digital_result_backup": backup

    }):

        comparison = load_source(
            "isolated_recovery_comparison",
            ROOT / "app" / "services" /
            "sync_recovery_comparison.py"
        )


def synthetic_record():

    return {
        "queue_id": 1,
        "election_id": 10,
        "payload": {
            "serial_number": "DEMO_" + "A" * 64,
            "candidate_name": "Synthetic Candidate A"
        }
    }


def matching_document():

    record = synthetic_record()

    collection = backup.build_collection_path(
        record["election_id"]
    )

    return {
        "name": (
            "projects/isolated-test-project/"
            "databases/(default)/documents/"
            f"{collection}/"
            f"{record['payload']['serial_number']}"
        ),
        "fields": {
            key: {"stringValue": value}
            for key, value in record["payload"].items()
        }
    }


def classify(status, document):

    return comparison.classify_remote_document(
        synthetic_record(),
        1,
        status,
        document
    )


class RecoveryComparisonTests(unittest.TestCase):

    def test_matching_document(self):

        result = classify(200, matching_document())

        self.assertEqual(
            result["status"], "DOCUMENT_MATCH"
        )

    def test_conflicting_candidate(self):

        document = matching_document()

        document["fields"]["candidate_name"] = {
            "stringValue": "Synthetic Candidate B"
        }

        result = classify(200, document)

        self.assertEqual(
            result["status"], "DOCUMENT_CONFLICT"
        )

    def test_extra_remote_field(self):

        document = matching_document()

        document["fields"]["unexpected"] = {
            "stringValue": "unexpected"
        }

        result = classify(200, document)

        self.assertEqual(
            result["status"], "DOCUMENT_CONFLICT"
        )

    def test_missing_remote_field(self):

        document = matching_document()

        del document["fields"]["candidate_name"]

        result = classify(200, document)

        self.assertEqual(
            result["status"], "DOCUMENT_CONFLICT"
        )

    def test_wrong_document_name(self):

        document = matching_document()

        document["name"] += "_wrong"

        result = classify(200, document)

        self.assertEqual(
            result["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

    def test_wrong_remote_project(self):

        document = matching_document()

        document["name"] = document["name"].replace(
            "isolated-test-project",
            "different-project"
        )

        result = classify(200, document)

        self.assertEqual(
            result["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

    def test_valid_document_not_found(self):

        result = classify(404, {
            "error": {
                "code": 404,
                "status": "NOT_FOUND"
            }
        })

        self.assertEqual(
            result["status"], "DOCUMENT_NOT_FOUND"
        )

    def test_invalid_not_found_response(self):

        result = classify(404, {
            "error": {
                "code": 403,
                "status": "PERMISSION_DENIED"
            }
        })

        self.assertEqual(
            result["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

    def test_unexpected_http_statuses(self):

        for status in (
            301, 400, 401, 403, 408,
            409, 429, 500, 503
        ):

            with self.subTest(status=status):

                result = classify(
                    status, matching_document()
                )

                self.assertEqual(
                    result["status"],
                    "REMOTE_OUTCOME_UNVERIFIED"
                )

    def test_invalid_status_types(self):

        for status in ("200", True, None, 200.0):

            with self.subTest(status=status):

                result = classify(
                    status, matching_document()
                )

                self.assertEqual(
                    result["status"],
                    "REMOTE_OUTCOME_UNVERIFIED"
                )

    def test_malformed_remote_document(self):

        for document in (None, [], "invalid", {}):

            with self.subTest(document=document):

                result = classify(200, document)

                self.assertEqual(
                    result["status"],
                    "REMOTE_OUTCOME_UNVERIFIED"
                )

    def test_all_outcomes_readonly(self):

        cases = (
            (200, matching_document()),
            (200, {
                "name": matching_document()["name"],
                "fields": {}
            }),
            (404, {
                "error": {
                    "code": 404,
                    "status": "NOT_FOUND"
                }
            }),
            (500, None)
        )

        for status, document in cases:

            result = classify(status, document)

            self.assertIs(result["read_only"], True)

            for flag in (
                "remote_outcome_verified",
                "marker_record_attribution_verified",
                "recovery_authorized",
                "resume_authorized"
            ):

                self.assertIs(result[flag], False)

    def test_input_document_preserved(self):

        document = matching_document()
        original = deepcopy(document)

        classify(200, document)

        self.assertEqual(document, original)


class SyntheticPayloadTests(unittest.TestCase):

    def test_valid_synthetic_payload(self):

        record = synthetic_record()

        self.assertEqual(
            backup.validate_cloud_export_payload(
                record, 1
            ),
            record["payload"]
        )

    def test_non_synthetic_candidate_rejected(self):

        record = synthetic_record()

        record["payload"]["candidate_name"] = (
            "Ordinary Candidate"
        )

        with self.assertRaises(ValueError):

            backup.validate_cloud_export_payload(
                record, 1
            )

    def test_non_demo_serial_rejected(self):

        record = synthetic_record()

        record["payload"]["serial_number"] = (
            "INVALID_SERIAL"
        )

        with self.assertRaises(ValueError):

            backup.validate_cloud_export_payload(
                record, 1
            )

    def test_unauthorized_payload_fields(self):

        for field in (
            "voter_id",
            "email",
            "encrypted_candidate",
            "biometric_data"
        ):

            with self.subTest(field=field):

                record = synthetic_record()

                record["payload"][field] = "test"

                with self.assertRaises(ValueError):

                    backup.validate_cloud_export_payload(
                        record, 1
                    )

    def test_extra_record_fields(self):

        record = synthetic_record()

        record["unexpected"] = True

        with self.assertRaises(ValueError):

            backup.validate_cloud_export_payload(
                record, 1
            )

    def test_queue_id_mismatch(self):

        with self.assertRaises(ValueError):

            backup.validate_cloud_export_payload(
                synthetic_record(), 2
            )

    def test_invalid_queue_ids(self):

        for queue_id in (0, -1, True, "1", None):

            with self.subTest(queue_id=queue_id):

                with self.assertRaises(ValueError):

                    backup.validate_cloud_export_payload(
                        synthetic_record(), queue_id
                    )

    def test_invalid_election_ids(self):

        for election_id in (0, -1, True, "10", None):

            with self.subTest(election_id=election_id):

                record = synthetic_record()

                record["election_id"] = election_id

                with self.assertRaises(ValueError):

                    backup.validate_cloud_export_payload(
                        record, 1
                    )

    def test_noncanonical_candidate_rejected(self):

        record = synthetic_record()

        record["payload"]["candidate_name"] = (
            " Synthetic Candidate A "
        )

        with self.assertRaises(ValueError):

            backup.validate_cloud_export_payload(
                record, 1
            )

    def test_all_allowed_synthetic_candidates(self):

        for name in (
            "Synthetic Candidate A",
            "Synthetic Candidate B",
            "Synthetic Candidate C"
        ):

            with self.subTest(name=name):

                record = synthetic_record()

                record["payload"]["candidate_name"] = name

                result = (
                    backup.validate_cloud_export_payload(
                        record, 1
                    )
                )

                self.assertEqual(
                    result["candidate_name"], name
                )

    def test_invalid_serial_formats(self):

        for serial in (
            "DEMO_" + "A" * 63,
            "DEMO_" + "A" * 65,
            "DEMO_" + "a" * 64,
            "DEMO_" + "G" * 64
        ):

            with self.subTest(serial=serial):

                record = synthetic_record()

                record["payload"]["serial_number"] = serial

                with self.assertRaises(ValueError):

                    backup.validate_cloud_export_payload(
                        record, 1
                    )

    def test_collection_path(self):

        self.assertEqual(
            backup.build_collection_path(10),
            "demo_elections/10/digital_voting_results"
        )

    def test_payload_input_preserved(self):

        record = synthetic_record()
        original = deepcopy(record)

        backup.validate_cloud_export_payload(
            record, 1
        )

        self.assertEqual(record, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
