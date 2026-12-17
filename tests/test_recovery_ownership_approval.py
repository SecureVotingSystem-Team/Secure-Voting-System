"""Isolated ownership and approval integration tests."""

import os
import sys
import hashlib
import unittest

from pathlib import Path
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch

from flask import request, session
from flask_login import login_user, logout_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy.orm import Session

import test_recovery_authorization as auth_tests
import test_recovery_ownership as ownership_tests
import test_recovery_approval as approval_tests


ACTION = auth_tests.ACTION

authorization = auth_tests.authorization
locking = ownership_tests.locking
approval = approval_tests.approval


class RecoveryOwnershipApprovalTests(unittest.TestCase):

    setUpAuthorization = (
        auth_tests.RecoveryAuthorizationIntegrationTests.setUp
    )

    login = (
        auth_tests.RecoveryAuthorizationIntegrationTests.login
    )

    def setUp(self):

        self.setUpAuthorization()

        self.lock_path = (
            Path(self.temp.name) / "integration_worker.lock"
        )

        patches = (

            patch.dict(sys.modules, {

                "app.services.sync_recovery_authorization":
                    authorization

            }),

            patch.object(
                locking,
                "DEFAULT_LOCK_PATH",
                self.lock_path
            ),

            patch.object(
                approval,
                "require_recovery_execution_owner",
                locking.require_recovery_execution_owner
            ),

            patch.dict(os.environ, {

                "FIREBASE_SYNC_ENABLED": "false",

                "FIREBASE_DEMO_ONLY": "true"

            }),

            patch(
                "socket.socket.connect",
                side_effect=AssertionError(
                    "REAL_NETWORK_CONNECTION_PROHIBITED"
                )
            )

        )

        for item in patches:

            item.start()

            self.addCleanup(item.stop)


    @contextmanager
    def request_context(
        self,
        user_id=1,
        fresh=True,
        csrf_mode="valid",
        payload=None,
        method="POST"
    ):

        if payload is None:

            payload = approval_tests.valid_request()

        with self.app.test_request_context(
            "/synthetic-recovery-integration",
            method=method,
            json=payload
        ):

            if user_id is not None:

                user = self.session.get(
                    auth_tests.SyntheticUser,
                    user_id
                )

                self.assertTrue(
                    login_user(user, fresh=fresh)
                )

            token = generate_csrf()

            if csrf_mode == "valid":

                request.environ[
                    "HTTP_X_CSRFTOKEN"
                ] = token

            elif csrf_mode == "invalid":

                request.environ[
                    "HTTP_X_CSRFTOKEN"
                ] = "invalid-synthetic-token"

            elif csrf_mode == "mismatch":

                session["csrf_token"] = (
                    "different-synthetic-session-token"
                )

                request.environ[
                    "HTTP_X_CSRFTOKEN"
                ] = token

            elif csrf_mode == "expired":

                request.environ[
                    "HTTP_X_CSRFTOKEN"
                ] = token

            elif csrf_mode != "missing":

                raise ValueError("UNKNOWN_TEST_CSRF_MODE")

            yield


    @contextmanager
    def recovery_scope(self, action=ACTION):

        with locking.SyncWorkerLock(
            lock_path=self.lock_path
        ):

            with locking.recovery_execution_scope(
                action
            ) as owner:

                yield owner


    def test_valid_approval_issuance(self):

        with self.request_context():

            with self.recovery_scope() as owner:

                token = approval.issue_recovery_approval(1)

                self.assertEqual(token.administrator_id, 1)

                self.assertEqual(token.queue_id, 1)

                self.assertEqual(token.action, ACTION)

                self.assertIs(token.owner, owner)


    def test_valid_approval_consumption(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                self.assertIs(
                    approval.consume_recovery_approval(
                        token, 1
                    ),
                    True
                )


    def test_unauthenticated_request_rejected(self):

        with self.request_context(user_id=None):

            with self.assertRaisesRegex(
                PermissionError,
                "AUTHENTICATION_REQUIRED"
            ):

                with self.recovery_scope():

                    self.fail("UNAUTHORIZED_SCOPE_ENTERED")


    def test_voter_rejected(self):

        with self.request_context(user_id=2):

            with self.assertRaisesRegex(
                PermissionError,
                "ADMIN_REQUIRED"
            ):

                with self.recovery_scope():

                    self.fail("UNAUTHORIZED_SCOPE_ENTERED")


    def test_stale_login_rejected(self):

        with self.request_context(fresh=False):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_FRESH_LOGIN_REQUIRED"
                ):

                    approval.issue_recovery_approval(1)


    def test_missing_csrf_rejected(self):

        with self.request_context(csrf_mode="missing"):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_CSRF_REJECTED"
                ):

                    approval.issue_recovery_approval(1)


    def test_invalid_csrf_rejected(self):

        with self.request_context(csrf_mode="invalid"):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_CSRF_REJECTED"
                ):

                    approval.issue_recovery_approval(1)


    def test_mismatched_csrf_rejected(self):

        with self.request_context(csrf_mode="mismatch"):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_CSRF_REJECTED"
                ):

                    approval.issue_recovery_approval(1)


    def test_expired_csrf_rejected(self):

        with self.request_context(csrf_mode="expired"):

            with self.recovery_scope():

                with patch.dict(
                    self.app.config,
                    {"WTF_CSRF_TIME_LIMIT": -1}
                ):

                    with self.assertRaisesRegex(
                        PermissionError,
                        "RECOVERY_CSRF_REJECTED"
                    ):

                        approval.issue_recovery_approval(1)


    def test_get_request_rejected(self):

        with self.request_context(method="GET"):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_POST_REQUIRED"
                ):

                    approval.issue_recovery_approval(1)


    def test_missing_execution_lock_rejected(self):

        with self.request_context():

            with self.assertRaisesRegex(
                RuntimeError,
                "WORKER_LOCK_OWNERSHIP_REQUIRED"
            ):

                with locking.recovery_execution_scope(
                    ACTION
                ):

                    self.fail("UNAUTHORIZED_SCOPE_ENTERED")


    def test_missing_recovery_ownership_rejected(self):

        with self.request_context():

            with self.assertRaisesRegex(
                RuntimeError,
                "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
            ):

                approval.issue_recovery_approval(1)


    def test_wrong_recovery_action_rejected(self):

        with self.request_context():

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_ACTION_NOT_ALLOWED"
            ):

                with self.recovery_scope("unknown_action"):

                    self.fail("UNAUTHORIZED_ACTION_ACCEPTED")


    def test_sync_enabled_rejected(self):

        with self.request_context():

            with patch.dict(os.environ, {

                "FIREBASE_SYNC_ENABLED": "true"

            }):

                with self.assertRaisesRegex(
                    RuntimeError,
                    "RECOVERY_REQUIRES_SYNC_DISABLED"
                ):

                    with self.recovery_scope():

                        self.fail("UNSAFE_SCOPE_ENTERED")


    def test_demo_mode_disabled_rejected(self):

        with self.request_context():

            with patch.dict(os.environ, {

                "FIREBASE_DEMO_ONLY": "false"

            }):

                with self.assertRaisesRegex(
                    RuntimeError,
                    "DEMO_MODE_REQUIRED"
                ):

                    with self.recovery_scope():

                        self.fail("UNSAFE_SCOPE_ENTERED")


    def test_explicit_confirmation_required(self):

        payload = approval_tests.valid_request()

        del payload["confirmation"]

        with self.request_context(payload=payload):

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_EXPLICIT_APPROVAL_REQUIRED"
                ):

                    approval.issue_recovery_approval(1)


    def test_duplicate_approval_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                approval.issue_recovery_approval(1)

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_ALREADY_ISSUED"
                ):

                    approval.issue_recovery_approval(1)


    def test_approval_reuse_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                approval.consume_recovery_approval(token, 1)

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_ALREADY_USED"
                ):

                    approval.consume_recovery_approval(
                        token, 1
                    )


    def test_forged_approval_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                forged = replace(token)

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_INVALID"
                ):

                    approval.consume_recovery_approval(
                        forged, 1
                    )


    def test_wrong_queue_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_SCOPE_MISMATCH"
                ):

                    approval.consume_recovery_approval(
                        token, 2
                    )


    def test_approval_transfer_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

        with self.request_context():

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_INVALID"
                ):

                    approval.consume_recovery_approval(
                        token, 1
                    )


    def test_revoked_administrator_after_approval(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                with Session(self.engine) as independent:

                    user = independent.get(
                        auth_tests.SyntheticUser, 1
                    )

                    user.role = "voter"

                    independent.commit()

                with self.assertRaisesRegex(
                    PermissionError,
                    "ADMIN_ROLE_REVALIDATION_FAILED"
                ):

                    approval.consume_recovery_approval(
                        token, 1
                    )


    def test_logout_after_approval(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                logout_user()

                with self.assertRaises(PermissionError):

                    approval.consume_recovery_approval(
                        token, 1
                    )


    def test_ownership_released_after_approval(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

            with self.assertRaisesRegex(
                RuntimeError,
                "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
            ):

                approval.consume_recovery_approval(
                    token, 1
                )


    def test_changed_ownership_rejected(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

            with self.recovery_scope():

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_APPROVAL_OWNERSHIP_CHANGED"
                ):

                    approval.consume_recovery_approval(
                        token, 1
                    )


    def test_sync_enabled_after_approval(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                with patch.dict(os.environ, {

                    "FIREBASE_SYNC_ENABLED": "true"

                }):

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "RECOVERY_REQUIRES_SYNC_DISABLED"
                    ):

                        approval.consume_recovery_approval(
                            token, 1
                        )


    def test_demo_mode_disabled_after_approval(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                with patch.dict(os.environ, {

                    "FIREBASE_DEMO_ONLY": "false"

                }):

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "DEMO_MODE_REQUIRED"
                    ):

                        approval.consume_recovery_approval(
                            token, 1
                        )


    def test_database_content_preserved(self):

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                approval.consume_recovery_approval(
                    token, 1
                )

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


    def test_successful_scope_cleanup(self):

        with self.request_context():

            with self.recovery_scope():

                token = approval.issue_recovery_approval(1)

                approval.consume_recovery_approval(
                    token, 1
                )

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )

        self.assertIsNone(
            locking.get_current_execution_lock()
        )


    def test_exception_scope_cleanup(self):

        with self.request_context():

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_INTEGRATION_FAILURE"
            ):

                with self.recovery_scope():

                    approval.issue_recovery_approval(1)

                    raise RuntimeError(
                        "SYNTHETIC_INTEGRATION_FAILURE"
                    )

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )

        self.assertIsNone(
            locking.get_current_execution_lock()
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)

