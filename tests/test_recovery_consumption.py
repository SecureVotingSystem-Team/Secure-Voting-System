"""Isolated recovery approval consumption regression tests."""

import unittest

from dataclasses import replace
from types import SimpleNamespace

import test_recovery_approval as approval_tests

approval = approval_tests.approval
ACTION = approval_tests.ACTION


class RecoveryConsumptionTests(unittest.TestCase):

    setUp = approval_tests.RecoveryApprovalTests.setUp

    request_context = approval_tests.RecoveryApprovalTests.request_context

    def consume(self, token, queue_id=1):

        return approval.consume_recovery_approval(
            token,
            queue_id
        )

    def test_valid_approval_consumption(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.consume(token)

    def test_approval_reuse_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.consume(token)

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(token)

    def test_missing_approval_rejected(self):

        with self.request_context():

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(None)

    def test_forged_approval_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            forged = replace(token)

            self.assertIsNot(forged, token)

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(forged)

    def test_wrong_queue_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(token, 2)

    def test_different_request_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

        with self.request_context():

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(token)

    def test_changed_owner_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.ownership.return_value = SimpleNamespace(
                administrator_id=1,
                action=ACTION
            )

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(token)

    def test_changed_administrator_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.owner.administrator_id = 2

            with self.assertRaises(
                (PermissionError, ValueError, RuntimeError)
            ):

                self.consume(token)

    def test_lost_ownership_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.ownership.side_effect = PermissionError(
                "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
            )

            with self.assertRaises(PermissionError):

                self.consume(token)

    def test_consumption_outside_request_rejected(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

        with self.assertRaises(
            (PermissionError, ValueError, RuntimeError)
        ):

            self.consume(token)


if __name__ == "__main__":

    unittest.main(verbosity=2)

