"""Complete isolated recovery workflow integration tests."""

import hashlib
import sqlite3
import unittest

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch, call

import test_recovery_authorization as auth_tests
import test_recovery_ownership_approval as security_tests
import test_recovery_evidence as evidence_tests
import test_recovery_readonly_payload as payload_tests
import test_recovery_cloud as cloud_tests
import test_recovery_decision as decision_tests


locking = security_tests.locking
approval = security_tests.approval
readonly = auth_tests.readonly
evidence = evidence_tests.evidence
resolver = payload_tests.resolver
interface = payload_tests.interface
cloud = cloud_tests.cloud
decision = decision_tests.decision


class RecoveryWorkflowIntegrationTests(unittest.TestCase):

    request_context = (
        security_tests.RecoveryOwnershipApprovalTests.request_context
    )

    recovery_scope = (
        security_tests.RecoveryOwnershipApprovalTests.recovery_scope
    )

    setUpAuthorization = (
        auth_tests.RecoveryAuthorizationIntegrationTests.setUp
    )

    def setUp(self):

        security_tests.RecoveryOwnershipApprovalTests.setUp(self)

        self.prepare_database()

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
            f"{cloud_tests.BASE_URL}/{self.collection}/"
            f"{self.record['payload']['serial_number']}"
        )

        self.document = {
            "name": (
                f"projects/{cloud_tests.PROJECT}/"
                "databases/(default)/documents/"
                f"{self.collection}/"
                f"{self.record['payload']['serial_number']}"
            ),
            "fields": {
                key: {"stringValue": value}
                for key, value in self.record["payload"].items()
            }
        }

        self.response = Mock(
            spec=["url", "status_code", "json", "close"]
        )

        self.response.url = self.url
        self.response.status_code = 200
        self.response.json.return_value = deepcopy(self.document)

        self.http = Mock(spec=["get"])
        self.http.get.return_value = self.response

        self.client = SimpleNamespace(
            project_id=cloud_tests.PROJECT,
            database_id="(default)",
            base_url=cloud_tests.BASE_URL,
            sync_enabled=False,
            session=self.http,
            close=Mock()
        )

        self.bind(
            readonly,
            "EXPECTED_TRIGGER_SHA256",
            self.trigger_hashes
        )

        self.bind(
            evidence,
            "require_recovery_execution_owner",
            locking.require_recovery_execution_owner
        )

        self.bind(
            evidence,
            "open_recovery_readonly_connection",
            readonly.open_recovery_readonly_connection
        )

        self.marker = Mock(
            return_value="UNRESOLVED_SYNC_FAILURE_LATCH"
        )

        self.bind(
            evidence,
            "get_failure_latch_reason",
            self.marker
        )

        self.bind(
            resolver,
            "require_recovery_execution_owner",
            locking.require_recovery_execution_owner
        )

        self.bind(
            resolver,
            "open_recovery_readonly_connection",
            readonly.open_recovery_readonly_connection
        )

        self.decrypt = Mock(
            side_effect=self.synthetic_decryption
        )

        self.bind(
            resolver,
            "decrypt_vote_choice",
            self.decrypt
        )

        self.bind(
            interface,
            "resolve_readonly_recovery_payload",
            resolver.resolve_readonly_recovery_payload
        )

        self.bind(
            cloud,
            "require_approval_request",
            approval.require_approval_request
        )

        self.bind(
            cloud,
            "require_recovery_execution_owner",
            locking.require_recovery_execution_owner
        )

        self.bind(
            cloud,
            "consume_recovery_approval",
            approval.consume_recovery_approval
        )

        self.bind(
            cloud,
            "resolve_recovery_payload",
            interface.resolve_recovery_payload
        )

        self.initialize = Mock(return_value=self.client)

        self.bind(
            cloud,
            "initialize_sync_client",
            self.initialize
        )


    def bind(self, module, name, value):

        item = patch.object(module, name, value)

        item.start()

        self.addCleanup(item.stop)


    def prepare_database(self):

        with sqlite3.connect(
            str(self.database_path)
        ) as connection:

            connection.executescript("""
                CREATE TABLE digital_result_queue (
                    id INTEGER PRIMARY KEY,
                    election_id INTEGER,
                    serial_number TEXT,
                    status TEXT,
                    encrypted_candidate BLOB,
                    retry_count INTEGER,
                    synced_at TEXT,
                    next_retry_at TEXT,
                    last_error TEXT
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
                    10, 1, 1, '2020-01-01T12:00:00'
                );

                INSERT INTO candidates VALUES
                    (101, 10, 'Synthetic Candidate A'),
                    (102, 10, 'Synthetic Candidate B'),
                    (103, 10, 'Synthetic Candidate C');

                CREATE TRIGGER protect_synthetic_queue
                BEFORE DELETE ON digital_result_queue
                BEGIN
                    SELECT RAISE(ABORT, 'PROTECTED');
                END;
            """)

            for queue_id, character, encrypted in (
                (1, "A", b"synthetic-a"),
                (2, "B", b"synthetic-b"),
                (3, "C", b"synthetic-c")
            ):

                connection.execute("""
                    INSERT INTO digital_result_queue
                    VALUES (?, ?, ?, ?, ?, 0, NULL, NULL, NULL)
                """, (
                    queue_id,
                    10,
                    "DEMO_" + character * 64,
                    "pending",
                    encrypted
                ))

            definition = connection.execute("""
                SELECT sql FROM sqlite_master
                WHERE type='trigger'
                AND name='protect_synthetic_queue'
            """).fetchone()[0]

            self.trigger_hashes = {
                "protect_synthetic_queue": hashlib.sha256(
                    definition.encode("utf-8")
                ).hexdigest()
            }

            connection.commit()

        connection.close()


    def synthetic_decryption(self, encrypted):

        return {
            b"synthetic-a": 101,
            b"synthetic-b": 102,
            b"synthetic-c": 103
        }[encrypted]


    def change_database(self, statement, parameters=()):

        connection = sqlite3.connect(
            str(self.database_path)
        )

        try:

            connection.execute(statement, parameters)
            connection.commit()

        finally:

            connection.close()


    def database_hash(self):

        return hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()


    def workflow(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                local = evidence.inspect_local_recovery_evidence()

                remote = cloud.inspect_remote_recovery_document(
                    1, token
                )

                result = decision.build_reconciliation_decision(
                    local, remote
                )

                return local, remote, result


    def assert_advisory(self, result):

        self.assertEqual(
            result["status"], "ADVISORY_ONLY"
        )

        for flag in (
            "administrator_approval_required",
            "recommendation_only",
            "read_only",
            "preserve_existing_pause",
            "preserve_failure_evidence"
        ):

            self.assertIs(result[flag], True)

        for flag in (
            "automatic_execution_allowed",
            "executed",
            "evidence_authenticity_verified",
            "marker_record_attribution_verified",
            "remote_outcome_verified",
            "recovery_authorized",
            "retransmission_authorized",
            "marker_clearance_authorized",
            "queue_modification_authorized",
            "resume_authorized"
        ):

            self.assertIs(result[flag], False)


    def assert_cleanup(self):

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )

        self.assertIsNone(
            locking.get_current_execution_lock()
        )


    def test_matching_document_workflow(self):

        local, remote, result = self.workflow()

        self.assertEqual(local["queue_total"], 3)

        self.assertEqual(
            local["queue_counts"]["pending"], 3
        )

        self.assertEqual(
            remote["status"], "DOCUMENT_MATCH"
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_EXISTING_PERSISTENCE_EVIDENCE"
        )

        self.assert_advisory(result)


    def test_document_not_found_workflow(self):

        self.response.status_code = 404

        self.response.json.return_value = {
            "error": {
                "code": 404,
                "status": "NOT_FOUND"
            }
        }

        _, remote, result = self.workflow()

        self.assertEqual(
            remote["status"], "DOCUMENT_NOT_FOUND"
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_RETRANSMISSION_ELIGIBILITY"
        )

        self.assert_advisory(result)


    def test_document_conflict_workflow(self):

        document = deepcopy(self.document)

        document["fields"]["candidate_name"] = {
            "stringValue": "Synthetic Candidate B"
        }

        self.response.json.return_value = document

        _, remote, result = self.workflow()

        self.assertEqual(
            remote["status"], "DOCUMENT_CONFLICT"
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_DOCUMENT_CONFLICT"
        )

        self.assert_advisory(result)


    def test_unverified_remote_workflow(self):

        self.response.status_code = 503

        _, remote, result = self.workflow()

        self.assertEqual(
            remote["status"],
            "REMOTE_OUTCOME_UNVERIFIED"
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_UNVERIFIED_REMOTE_OUTCOME"
        )

        self.assert_advisory(result)


    def test_unavailable_marker_workflow(self):

        self.marker.return_value = "SYNTHETIC_MARKER_ERROR"

        local, _, result = self.workflow()

        self.assertEqual(
            local["marker_status"], "UNAVAILABLE"
        )

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_MARKER_AVAILABILITY"
        )

        self.assert_advisory(result)


    def test_absent_marker_workflow(self):

        self.marker.return_value = None

        local, _, result = self.workflow()

        self.assertEqual(
            local["marker_status"], "ABSENT"
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_RECOVERY_CONTEXT"
        )

        self.assert_advisory(result)


    def test_invalid_queue_metadata_workflow(self):

        self.change_database("""
            UPDATE digital_result_queue
            SET retry_count=-1
            WHERE id=2
        """)

        local, _, result = self.workflow()

        self.assertTrue(local["metadata_issues"])

        self.assertEqual(
            result["decision"],
            "INVESTIGATE_LOCAL_QUEUE_ISSUES"
        )

        self.assert_advisory(result)


    def test_ballot_presence_rejected(self):

        self.change_database(
            "INSERT INTO votes VALUES (10)"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_PAYLOAD_RESOLUTION_FAILED"
        ):

            self.workflow()

        self.decrypt.assert_not_called()
        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_participation_presence_rejected(self):

        self.change_database(
            "INSERT INTO voter_participation VALUES (10)"
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "RECOVERY_PAYLOAD_RESOLUTION_FAILED"
        ):

            self.workflow()

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_missing_trigger_rejected(self):

        self.change_database(
            "DROP TRIGGER protect_synthetic_queue"
        )

        with self.assertRaises(RuntimeError):

            self.workflow()

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_revoked_administrator_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                self.change_database("""
                    UPDATE users
                    SET role='voter'
                    WHERE id=1
                """)

                with self.assertRaisesRegex(
                    PermissionError,
                    "ADMIN_ROLE_REVALIDATION_FAILED"
                ):

                    cloud.inspect_remote_recovery_document(
                        1, token
                    )

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_approval_reuse_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                cloud.inspect_remote_recovery_document(
                    1, token
                )

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_ALREADY_USED"
                ):

                    cloud.inspect_remote_recovery_document(
                        1, token
                    )

        self.http.get.assert_called_once()

        self.assert_cleanup()


    def test_missing_approval_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_INVALID"
                ):

                    cloud.inspect_remote_recovery_document(
                        1, None
                    )

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_payload_changed_before_request(self):

        def initialize_changed_payload():

            self.change_database("""
                UPDATE digital_result_queue
                SET serial_number=?
                WHERE id=1
            """, ("DEMO_" + "D" * 64,))

            return self.client

        self.initialize.side_effect = (
            initialize_changed_payload
        )

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_PAYLOAD_CHANGED"
        ):

            self.workflow()

        self.http.get.assert_not_called()
        self.client.close.assert_called_once_with()

        self.assert_cleanup()


    def test_payload_changed_after_request(self):

        def changed_response(*args, **kwargs):

            self.change_database("""
                UPDATE digital_result_queue
                SET serial_number=?
                WHERE id=1
            """, ("DEMO_" + "D" * 64,))

            return self.response

        self.http.get.side_effect = changed_response

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_PAYLOAD_CHANGED"
        ):

            self.workflow()

        self.response.close.assert_called_once_with()
        self.client.close.assert_called_once_with()

        self.assert_cleanup()


    def test_network_failure_cleanup(self):

        self.http.get.side_effect = OSError(
            "SYNTHETIC_INTERNAL_NETWORK_ERROR"
        )

        before = self.database_hash()

        with self.assertRaisesRegex(
            RuntimeError,
            "^RECOVERY_CLOUD_REQUEST_FAILED$"
        ):

            self.workflow()

        self.client.close.assert_called_once_with()

        self.assertEqual(before, self.database_hash())

        self.assert_cleanup()


    def test_exact_readonly_http_request(self):

        self.workflow()

        self.assertEqual(
            self.http.method_calls,
            [
                call.get(
                    self.url,
                    timeout=15,
                    allow_redirects=False
                )
            ]
        )


    def test_database_content_preserved(self):

        before = self.database_hash()

        self.workflow()

        self.assertEqual(
            before, self.database_hash()
        )


    def test_all_execution_permissions_denied(self):

        _, _, result = self.workflow()

        self.assert_advisory(result)


    def test_successful_resource_cleanup(self):

        self.workflow()

        self.response.close.assert_called_once_with()
        self.client.close.assert_called_once_with()

        self.assert_cleanup()


    def test_invalid_csrf_blocks_workflow(self):

        with self.request_context(csrf_mode="invalid"):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_CSRF_REJECTED"
                ):

                    approval.issue_recovery_approval(1)

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


    def test_stale_login_blocks_workflow(self):

        with self.request_context(fresh=False):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_FRESH_LOGIN_REQUIRED"
                ):

                    approval.issue_recovery_approval(1)

        self.initialize.assert_not_called()
        self.http.get.assert_not_called()

        self.assert_cleanup()


if __name__ == "__main__":

    unittest.main(verbosity=2)

