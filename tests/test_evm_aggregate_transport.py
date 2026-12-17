import unittest

from unittest.mock import MagicMock, patch

from app.services import fictional_evm_totals as exporter
from app.services.synthetic_live_transport import EXPECTED_BASE_URL


class TestAggregateCloudTransport(unittest.TestCase):

    def setUp(self):

        self.snapshot = {
            "collection": "fictional_evm_candidate_totals",
            "document_id": "ELECTION-1-FINAL",
            "document": {
                "fields": {
                    "election_id": {"integerValue": "1"},
                    "total_votes": {"integerValue": "10"},
                    "fictional_only": {"booleanValue": True},
                    "candidate_totals": {
                        "mapValue": {
                            "fields": {
                                "Fictional Candidate A": {
                                    "integerValue": "4"
                                },
                                "Fictional Candidate B": {
                                    "integerValue": "3"
                                },
                                "Fictional Candidate C": {
                                    "integerValue": "3"
                                }
                            }
                        }
                    }
                }
            }
        }

        self.client = MagicMock()
        self.client.sync_enabled = True
        self.client.base_url = EXPECTED_BASE_URL
        self.client.timeout = 15

        self.response = MagicMock()
        self.response.status_code = 200

        self.response.json.return_value = {
            "name": (
                "projects/voting-system-ed7f5/"
                "databases/(default)/documents/"
                "fictional_evm_candidate_totals/"
                "ELECTION-1-FINAL"
            ),
            "fields": self.snapshot["document"]["fields"]
        }

        self.client.session.post.return_value = self.response
        self.client.session.get.return_value = self.response

        patches = [
            patch.object(
                exporter,
                "require_standalone_export_environment"
            ),
            patch.object(
                exporter,
                "build_evm_totals_document",
                return_value=self.snapshot
            ),
            patch(
                "app.services.digital_result_backup."
                "initialize_sync_client",
                return_value=self.client
            )
        ]

        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_successful_upload(self):

        result = exporter.upload_evm_totals(1)

        self.assertEqual(result["status"], "CREATED")
        self.assertEqual(
            result["document_id"], "ELECTION-1-FINAL"
        )

        self.client.session.post.assert_called_once()
        self.client.session.get.assert_not_called()
        self.client.close.assert_called_once()

    def test_duplicate_document(self):

        conflict = MagicMock()
        conflict.status_code = 409

        self.client.session.post.return_value = conflict

        result = exporter.upload_evm_totals(1)

        self.assertEqual(
            result["status"], "ALREADY_EXISTS"
        )

        self.client.session.get.assert_called_once()
        self.client.close.assert_called_once()

    def test_incorrect_document_name(self):

        self.response.json.return_value["name"] = (
            "INCORRECT-DOCUMENT"
        )

        with self.assertRaisesRegex(
            RuntimeError, "DOCUMENT_NAME_MISMATCH"
        ):
            exporter.upload_evm_totals(1)

        self.client.close.assert_called_once()

    def test_incorrect_document_content(self):

        self.response.json.return_value["fields"] = {}

        with self.assertRaisesRegex(
            RuntimeError, "DOCUMENT_CONTENT_MISMATCH"
        ):
            exporter.upload_evm_totals(1)

        self.client.close.assert_called_once()

    def test_invalid_destination(self):

        self.client.base_url = "https://example.invalid"

        with self.assertRaisesRegex(
            PermissionError, "INVALID_DESTINATION"
        ):
            exporter.upload_evm_totals(1)

        self.client.session.post.assert_not_called()
        self.client.close.assert_called_once()

    def test_disabled_synchronization(self):

        self.client.sync_enabled = False

        with self.assertRaisesRegex(
            PermissionError, "SYNC_DISABLED"
        ):
            exporter.upload_evm_totals(1)

        self.client.session.post.assert_not_called()
        self.client.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
