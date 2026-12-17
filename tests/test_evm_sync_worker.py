import unittest

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from requests.exceptions import Timeout

from app.services import fictional_evm_sync_worker as worker
from app.services.digital_result_backup import (
    classify_http_error,
    DigitalResultSyncError
)


class TestEVMSyncWorker(unittest.TestCase):

    def setUp(self):

        self.record = SimpleNamespace(
            id=1,
            serial_number="TEST-RECEIPT",
            status="pending",
            retry_count=0,
            next_retry_at=None,
            last_error=None,
            synced_at=None
        )

        self.database = MagicMock()
        self.model = MagicMock()

        from sqlalchemy import column, DateTime, String, Integer

        self.model.next_retry_at = column(
            "next_retry_at", DateTime()
        )

        self.model.status = column(
            "status", String()
        )

        self.model.id = column(
            "id", Integer()
        )

        self.model.query.filter.return_value \
            .order_by.return_value \
            .limit.return_value \
            .all.return_value = [self.record]

        self.database.session.get.return_value = self.record

        patches = {
            "db": self.database,
            "VoteSyncQueue": self.model,
            "require_standalone_export_environment": MagicMock(),
            "upload_evm_receipt": MagicMock()
        }

        self.patcher = patch.multiple(worker, **patches)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_successful_upload(self):

        worker.upload_evm_receipt.return_value = {
            "status": "CREATED",
            "document_id": self.record.serial_number
        }

        result = worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "synced")
        self.assertEqual(result["synced"], 1)
        self.assertIsNotNone(self.record.synced_at)

    def test_network_failure(self):

        worker.upload_evm_receipt.side_effect = Timeout()

        result = worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "pending")
        self.assertEqual(self.record.retry_count, 1)
        self.assertEqual(result["retried"], 1)

        self.assertEqual(
            self.record.last_error,
            "NETWORK_UNAVAILABLE"
        )

        self.assertGreater(
            self.record.next_retry_at,
            datetime.now(timezone.utc).replace(tzinfo=None)
        )

    def test_successful_retry(self):

        self.record.retry_count = 1
        self.record.last_error = "NETWORK_UNAVAILABLE"

        worker.upload_evm_receipt.return_value = {
            "status": "CREATED",
            "document_id": self.record.serial_number
        }

        result = worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "synced")
        self.assertEqual(result["synced"], 1)
        self.assertEqual(self.record.retry_count, 1)
        self.assertIsNone(self.record.last_error)
        self.assertIsNone(self.record.next_retry_at)

    def test_existing_cloud_document(self):

        worker.upload_evm_receipt.return_value = {
            "status": "ALREADY_EXISTS",
            "document_id": self.record.serial_number
        }

        result = worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "synced")
        self.assertEqual(result["synced"], 1)

    def test_permanent_error(self):

        worker.upload_evm_receipt.side_effect = (
            classify_http_error(400)
        )

        result = worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "failed")
        self.assertEqual(self.record.last_error, "HTTP_400")
        self.assertEqual(result["failed"], 1)

    def test_authorization_error(self):

        worker.upload_evm_receipt.side_effect = (
            classify_http_error(403)
        )

        with self.assertRaises(DigitalResultSyncError):
            worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "pending")
        self.database.session.commit.assert_not_called()

    def test_receipt_mismatch(self):

        worker.upload_evm_receipt.return_value = {
            "status": "CREATED",
            "document_id": "INCORRECT-RECEIPT"
        }

        with self.assertRaisesRegex(
            RuntimeError, "SERIAL_MISMATCH"
        ):
            worker.synchronize_pending_evm_receipts(1)

        self.assertEqual(self.record.status, "pending")
        self.database.session.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
