"""Isolated recovery approval regression tests."""

import sys
import types
import unittest
import importlib.util

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask


ROOT = Path(__file__).resolve().parents[1]

ACTION = "investigate_firebase_persistence_failure"

CONFIRMATION = "APPROVE_READ_ONLY_SYNTHETIC_INSPECTION"


def forbidden_ownership(*args, **kwargs):

    raise PermissionError(
        "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
    )


ownership_stub = types.ModuleType(
    "app.services.sync_worker_lock"
)

ownership_stub.require_recovery_execution_owner = (
    forbidden_ownership
)


MODULE_NAME = "isolated_recovery_approval"

spec = importlib.util.spec_from_file_location(
    MODULE_NAME,
    ROOT / "app" / "services" /
    "sync_recovery_approval.py"
)

approval = importlib.util.module_from_spec(spec)


with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType("app.services"),

    "app.services.sync_worker_lock": ownership_stub,

    MODULE_NAME: approval

}):

    spec.loader.exec_module(approval)


def valid_request():

    return {
        "action": ACTION,
        "queue_id": 1,
        "confirmation": CONFIRMATION
    }


class RecoveryApprovalTests(unittest.TestCase):

    def setUp(self):

        self.app = Flask("isolated_approval_tests")

        self.app.config.update(
            TESTING=True,
            SECRET_KEY="synthetic-test-key"
        )

        self.owner = SimpleNamespace(
            administrator_id=1,
            action=ACTION
        )

        patches = (
            patch.object(
                approval,
                "login_fresh",
                return_value=True
            ),
            patch.object(
                approval,
                "validate_csrf",
                return_value=None
            ),
            patch.object(
                approval,
                "require_recovery_execution_owner",
                return_value=self.owner
            )
        )

        self.fresh_login = patches[0].start()
        self.csrf = patches[1].start()
        self.ownership = patches[2].start()

        for item in patches:
            self.addCleanup(item.stop)


    def request_context(self, payload=None, method="POST"):

        if payload is None:
            payload = valid_request()

        return self.app.test_request_context(
            "/synthetic-recovery-test",
            method=method,
            json=payload,
            headers={
                "X-CSRFToken": "synthetic-test-token"
            }
        )


    def test_request_context_required(self):

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_REQUEST_CONTEXT_REQUIRED"
        ):

            approval.require_approval_request()


    def test_post_required(self):

        with self.request_context(method="GET"):

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_POST_REQUIRED"
            ):

                approval.require_approval_request()


    def test_fresh_login_required(self):

        self.fresh_login.return_value = False

        with self.request_context():

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_FRESH_LOGIN_REQUIRED"
            ):

                approval.require_approval_request()


    def test_csrf_rejection(self):

        self.csrf.side_effect = ValueError(
            "Synthetic invalid CSRF"
        )

        with self.request_context():

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_CSRF_REJECTED"
            ):

                approval.require_approval_request()


    def test_csrf_header_forwarded(self):

        with self.request_context():

            approval.require_approval_request()

            self.csrf.assert_called_with(
                "synthetic-test-token"
            )


    def test_valid_approval(self):

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            self.assertEqual(token.queue_id, 1)
            self.assertEqual(token.administrator_id, 1)
            self.assertEqual(token.action, ACTION)
            self.assertIs(token.owner, self.owner)


    def test_invalid_queue_identifiers(self):

        for queue_id in (0, -1, True, "1", None):

            with self.subTest(queue_id=queue_id):

                with self.request_context():

                    with self.assertRaises(
                        (ValueError, PermissionError)
                    ):

                        approval.issue_recovery_approval(
                            queue_id
                        )


    def test_wrong_request_action(self):

        payload = valid_request()
        payload["action"] = "unknown_action"

        with self.request_context(payload):

            with self.assertRaises(
                (ValueError, PermissionError)
            ):

                approval.issue_recovery_approval(1)


    def test_wrong_request_queue(self):

        payload = valid_request()
        payload["queue_id"] = 2

        with self.request_context(payload):

            with self.assertRaises(
                (ValueError, PermissionError)
            ):

                approval.issue_recovery_approval(1)


    def test_wrong_confirmation(self):

        payload = valid_request()
        payload["confirmation"] = "INVALID"

        with self.request_context(payload):

            with self.assertRaises(
                (ValueError, PermissionError)
            ):

                approval.issue_recovery_approval(1)


    def test_extra_request_field(self):

        payload = valid_request()
        payload["unexpected"] = True

        with self.request_context(payload):

            with self.assertRaises(
                (ValueError, PermissionError)
            ):

                approval.issue_recovery_approval(1)


    def test_missing_confirmation(self):

        payload = valid_request()
        del payload["confirmation"]

        with self.request_context(payload):

            with self.assertRaises(
                (ValueError, PermissionError)
            ):

                approval.issue_recovery_approval(1)


    def test_ownership_required(self):

        self.ownership.side_effect = PermissionError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

        with self.request_context():

            with self.assertRaises(PermissionError):

                approval.issue_recovery_approval(1)


    def test_duplicate_approval_rejected(self):

        with self.request_context():

            approval.issue_recovery_approval(1)

            with self.assertRaises(
                (ValueError, PermissionError, RuntimeError)
            ):

                approval.issue_recovery_approval(1)


    def test_approval_is_immutable(self):

        from dataclasses import FrozenInstanceError

        with self.request_context():

            token = approval.issue_recovery_approval(1)

            with self.assertRaises(FrozenInstanceError):

                token.queue_id = 2


if __name__ == "__main__":

    unittest.main(verbosity=2)

