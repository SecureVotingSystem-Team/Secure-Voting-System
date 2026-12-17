"""Isolated Firebase recovery cloud regression tests."""

import sys
import types
import unittest
import importlib.util

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_recovery_comparison as comparison_tests


ROOT = Path(__file__).resolve().parents[1]

ACTION = "investigate_firebase_persistence_failure"

PROJECT = comparison_tests.comparison.EXPECTED_PROJECT

BASE_URL = (
    "https://firestore.googleapis.com/v1/projects/"
    f"{PROJECT}/databases/(default)/documents"
)


def forbidden_operation(*args, **kwargs):

    raise AssertionError(
        "UNEXPECTED_EXTERNAL_OPERATION"
    )


def make_stub(name, **attributes):

    module = types.ModuleType(name)

    for key, value in attributes.items():

        setattr(module, key, value)

    return module


ownership_stub = make_stub(
    "app.services.sync_worker_lock",
    require_recovery_execution_owner=forbidden_operation
)

approval_stub = make_stub(
    "app.services.sync_recovery_approval",
    require_approval_request=forbidden_operation,
    consume_recovery_approval=forbidden_operation
)

payload_stub = make_stub(
    "app.services.sync_recovery_payload",
    resolve_recovery_payload=forbidden_operation
)

firebase_stub = make_stub(
    "app.services.firebase_rest",
    EXPECTED_PROJECT=PROJECT
)

backup_stub = make_stub(
    "app.services.digital_result_backup",
    initialize_sync_client=forbidden_operation,
    validate_cloud_export_payload=(
        comparison_tests.backup.validate_cloud_export_payload
    ),
    build_collection_path=(
        comparison_tests.backup.build_collection_path
    )
)


spec = importlib.util.spec_from_file_location(
    "isolated_recovery_cloud",
    ROOT / "app" / "services" / "sync_recovery_cloud.py"
)

cloud = importlib.util.module_from_spec(spec)

with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType("app.services"),

    "app.services.sync_worker_lock":
        ownership_stub,

    "app.services.sync_recovery_approval":
        approval_stub,

    "app.services.sync_recovery_payload":
        payload_stub,

    "app.services.sync_recovery_comparison":
        comparison_tests.comparison,

    "app.services.digital_result_backup":
        backup_stub,

    "app.services.firebase_rest":
        firebase_stub

}):

    spec.loader.exec_module(cloud)


class RecoveryCloudTests(unittest.TestCase):

    def setUp(self):

        network_patch = patch(
            "socket.socket.connect",
            side_effect=AssertionError(
                "REAL_NETWORK_CONNECTION_PROHIBITED"
            )
        )

        network_patch.start()

        self.addCleanup(network_patch.stop)

        self.owner = object()

        self.approval = object()

        self.record = {

            "queue_id": 1,

            "election_id": 10,

            "payload": {

                "serial_number": "DEMO_" + "A" * 64,

                "candidate_name": "Synthetic Candidate A"
            }
        }

        self.collection = (
            "demo_elections/10/digital_voting_results"
        )

        self.url = (
            f"{BASE_URL}/{self.collection}/"
            f"{self.record['payload']['serial_number']}"
        )

        self.document = {

            "name": (
                f"projects/{PROJECT}/"
                "databases/(default)/documents/"
                f"{self.collection}/"
                f"{self.record['payload']['serial_number']}"
            ),

            "fields": {

                key: {"stringValue": value}

                for key, value in
                self.record["payload"].items()
            }
        }

        self.response = Mock(
            spec=["url", "status_code", "json", "close"]
        )

        self.response.url = self.url

        self.response.status_code = 200

        self.response.json.return_value = deepcopy(
            self.document
        )

        self.session = Mock(spec=["get"])

        self.session.get.return_value = self.response

        self.client = SimpleNamespace(

            project_id=PROJECT,

            database_id="(default)",

            base_url=BASE_URL,

            sync_enabled=False,

            session=self.session,

            close=Mock()
        )

        def start_patch(name, **kwargs):

            item = patch.object(cloud, name, **kwargs)

            result = item.start()

            self.addCleanup(item.stop)

            return result

        self.request = start_patch(
            "require_approval_request",
            return_value=True
        )

        self.ownership = start_patch(
            "require_recovery_execution_owner",
            return_value=self.owner
        )

        self.consume = start_patch(
            "consume_recovery_approval",
            return_value=True
        )

        self.resolve = start_patch(
            "resolve_recovery_payload",
            side_effect=lambda queue_id: deepcopy(self.record)
        )

        self.initialize = start_patch(
            "initialize_sync_client",
            return_value=self.client
        )


    def inspect(self, queue_id=1):

        return cloud.inspect_remote_recovery_document(
            queue_id,
            self.approval
        )


    def assert_no_cloud_request(self):

        self.session.get.assert_not_called()


    def assert_cleanup(self):

        self.response.close.assert_called_once_with()

        self.client.close.assert_called_once_with()


    def test_matching_document(self):

        result = self.inspect()

        self.assertEqual(
            result["status"],
            "DOCUMENT_MATCH"
        )

        self.assertTrue(result["matching_document"])

        self.assert_cleanup()


    def test_document_not_found(self):

        self.response.status_code = 404

        self.response.json.return_value = {

            "error": {

                "code": 404,

                "status": "NOT_FOUND"
            }
        }

        result = self.inspect()

        self.assertEqual(
            result["status"],
            "DOCUMENT_NOT_FOUND"
        )

        self.assert_cleanup()


    def test_document_conflict(self):

        self.response.json.return_value["fields"][
            "candidate_name"
        ] = {"stringValue": "Synthetic Candidate B"}

        result = self.inspect()

        self.assertEqual(
            result["status"],
            "DOCUMENT_CONFLICT"
        )

        self.assert_cleanup()


    def test_malformed_document(self):

        self.response.json.return_value = []

        self.assertEqual(
            self.inspect()["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

        self.assert_cleanup()


    def test_invalid_json(self):

        self.response.json.side_effect = ValueError(
            "SYNTHETIC_JSON_ERROR"
        )

        self.assertEqual(
            self.inspect()["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

        self.assert_cleanup()


    def test_unexpected_http_statuses(self):

        for status in (201, 301, 403, 429, 500, "200", True):

            with self.subTest(status=status):

                self.response.status_code = status

                self.response.json.reset_mock()

                result = self.inspect()

                self.assertEqual(
                    result["status"],
                    "REMOTE_OUTCOME_UNVERIFIED"
                )

                self.response.json.assert_not_called()


    def test_exact_readonly_request(self):

        self.inspect()

        self.session.get.assert_called_once_with(
            self.url,
            timeout=15,
            allow_redirects=False
        )

        self.assertEqual(
            self.session.method_calls,
            [
                unittest.mock.call.get(
                    self.url,
                    timeout=15,
                    allow_redirects=False
                )
            ]
        )


    def test_invalid_queue_identifiers(self):

        for value in (
            None, True, False, 0, -1, "1", 1.0
        ):

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "INVALID_QUEUE_ID"
                ):

                    self.inspect(value)

        self.request.assert_not_called()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def test_missing_request_context(self):

        self.request.side_effect = PermissionError(
            "RECOVERY_REQUEST_CONTEXT_REQUIRED"
        )

        with self.assertRaises(PermissionError):

            self.inspect()

        self.consume.assert_not_called()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def test_missing_ownership(self):

        self.ownership.side_effect = PermissionError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

        with self.assertRaises(PermissionError):

            self.inspect()

        self.consume.assert_not_called()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def test_invalid_approval(self):

        self.consume.side_effect = PermissionError(
            "RECOVERY_APPROVAL_INVALID"
        )

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_APPROVAL_INVALID"
        ):

            self.inspect()

        self.resolve.assert_not_called()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def test_approval_consumed_once(self):

        self.inspect()

        self.consume.assert_called_once_with(
            self.approval,
            1
        )


    def test_payload_resolution_failure(self):

        self.resolve.side_effect = RuntimeError(
            "RECOVERY_PAYLOAD_RESOLUTION_FAILED"
        )

        with self.assertRaises(RuntimeError):

            self.inspect()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def test_invalid_synthetic_payload(self):

        self.record["payload"]["serial_number"] = (
            "INVALID_SERIAL"
        )

        with self.assertRaises(ValueError):

            self.inspect()

        self.initialize.assert_not_called()

        self.assert_no_cloud_request()


    def assert_destination_rejected(self):

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_CLOUD_DESTINATION_REJECTED"
        ):

            self.inspect()

        self.assert_no_cloud_request()

        self.client.close.assert_called_once_with()


    def test_wrong_project(self):

        self.client.project_id = "wrong-project"

        self.assert_destination_rejected()


    def test_wrong_database(self):

        self.client.database_id = "wrong-database"

        self.assert_destination_rejected()


    def test_wrong_base_url(self):

        self.client.base_url = "https://example.invalid"

        self.assert_destination_rejected()


    def test_enabled_synchronization_rejected(self):

        self.client.sync_enabled = True

        self.assert_destination_rejected()


    def test_non_boolean_sync_flag_rejected(self):

        self.client.sync_enabled = 0

        self.assert_destination_rejected()


    def test_ownership_changed_after_initialization(self):

        self.ownership.side_effect = [

            self.owner,

            object()
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_OWNERSHIP_CHANGED"
        ):

            self.inspect()

        self.assert_no_cloud_request()

        self.client.close.assert_called_once_with()


    def test_ownership_changed_before_request(self):

        self.ownership.side_effect = [

            self.owner,

            self.owner,

            object()
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_OWNERSHIP_CHANGED"
        ):

            self.inspect()

        self.assert_no_cloud_request()

        self.client.close.assert_called_once_with()


    def test_ownership_changed_after_response(self):

        self.ownership.side_effect = [

            self.owner,

            self.owner,

            self.owner,

            object()
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_OWNERSHIP_CHANGED"
        ):

            self.inspect()

        self.session.get.assert_called_once()

        self.assert_cleanup()


    def test_payload_changed_before_request(self):

        changed = deepcopy(self.record)

        changed["payload"]["candidate_name"] = (
            "Synthetic Candidate B"
        )

        self.resolve.side_effect = [

            deepcopy(self.record),

            changed
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_PAYLOAD_CHANGED"
        ):

            self.inspect()

        self.assert_no_cloud_request()

        self.client.close.assert_called_once_with()


    def test_payload_changed_after_response(self):

        changed = deepcopy(self.record)

        changed["payload"]["candidate_name"] = (
            "Synthetic Candidate B"
        )

        self.resolve.side_effect = [

            deepcopy(self.record),

            deepcopy(self.record),

            changed
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_PAYLOAD_CHANGED"
        ):

            self.inspect()

        self.session.get.assert_called_once()

        self.assert_cleanup()


    def test_request_revalidation_failure(self):

        self.request.side_effect = [

            True,

            PermissionError("RECOVERY_CSRF_REJECTED")
        ]

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_CSRF_REJECTED"
        ):

            self.inspect()

        self.assert_no_cloud_request()

        self.client.close.assert_called_once_with()


    def test_request_invalidated_after_response(self):

        self.request.side_effect = [

            True,

            True,

            True,

            PermissionError("RECOVERY_FRESH_LOGIN_REQUIRED")
        ]

        with self.assertRaises(PermissionError):

            self.inspect()

        self.assert_cleanup()


    def test_network_failure_sanitized(self):

        self.session.get.side_effect = RuntimeError(
            "SYNTHETIC_INTERNAL_NETWORK_ERROR"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "^RECOVERY_CLOUD_REQUEST_FAILED$"
        ):

            self.inspect()

        self.response.close.assert_not_called()

        self.client.close.assert_called_once_with()


    def test_response_url_mismatch(self):

        self.response.url = "https://example.invalid"

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_CLOUD_RESPONSE_URL_MISMATCH"
        ):

            self.inspect()

        self.response.json.assert_not_called()

        self.assert_cleanup()


    def test_missing_response_url(self):

        del self.response.url

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_CLOUD_RESPONSE_URL_MISMATCH"
        ):

            self.inspect()

        self.assert_cleanup()


    def test_revalidation_counts(self):

        self.inspect()

        self.assertEqual(
            self.request.call_count,
            4
        )

        self.assertEqual(
            self.ownership.call_count,
            4
        )

        self.assertEqual(
            self.resolve.call_count,
            3
        )

        for call in self.ownership.call_args_list:

            self.assertEqual(
                call.args,
                (ACTION,)
            )


    def test_authorization_flags_disabled(self):

        result = self.inspect()

        for field in (

            "remote_outcome_verified",

            "marker_record_attribution_verified",

            "recovery_authorized",

            "resume_authorized"
        ):

            with self.subTest(field=field):

                self.assertIs(result[field], False)

        self.assertIs(result["read_only"], True)


    def test_input_payload_preserved(self):

        before = deepcopy(self.record)

        self.inspect()

        self.assertEqual(
            self.record,
            before
        )


    def test_comparison_failure_cleanup(self):

        with patch.object(
            cloud,
            "classify_remote_document",
            side_effect=RuntimeError(
                "SYNTHETIC_COMPARISON_FAILURE"
            )
        ):

            with self.assertRaises(RuntimeError):

                self.inspect()

        self.assert_cleanup()


    def test_response_close_failure_client_cleanup(self):

        self.response.close.side_effect = RuntimeError(
            "SYNTHETIC_CLOSE_FAILURE"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_CLOSE_FAILURE"
        ):

            self.inspect()

        self.client.close.assert_called_once_with()


    def test_client_initialization_failure(self):

        self.initialize.side_effect = RuntimeError(
            "SYNTHETIC_INITIALIZATION_FAILURE"
        )

        with self.assertRaises(RuntimeError):

            self.inspect()

        self.assert_no_cloud_request()


if __name__ == "__main__":

    unittest.main(verbosity=2)

