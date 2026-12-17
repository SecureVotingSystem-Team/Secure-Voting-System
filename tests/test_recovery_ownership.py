"""Isolated execution ownership regression tests."""

import os
import sys
import types
import unittest
import tempfile
import threading
import importlib.util

from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]

ACTION = "investigate_firebase_persistence_failure"


def forbidden_authorization(*args, **kwargs):

    raise PermissionError(
        "SYNTHETIC_AUTHORIZATION_REQUIRED"
    )


authorization_stub = types.ModuleType(
    "app.services.sync_recovery_authorization"
)

authorization_stub.require_recovery_administrator = (
    forbidden_authorization
)


MODULE_NAME = "isolated_sync_worker_lock"

spec = importlib.util.spec_from_file_location(
    MODULE_NAME,
    ROOT / "app" / "services" /
    "sync_worker_lock.py"
)

locking = importlib.util.module_from_spec(spec)


with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType("app.services"),

    "app.services.sync_recovery_authorization":
        authorization_stub,

    MODULE_NAME: locking

}):

    spec.loader.exec_module(locking)


class RecoveryOwnershipTests(unittest.TestCase):

    def setUp(self):

        dependency_patch = patch.dict(sys.modules, {

            "app": types.ModuleType("app"),

            "app.services": types.ModuleType(
                "app.services"
            ),

            "app.services.sync_recovery_authorization":
                authorization_stub

        })

        dependency_patch.start()

        self.addCleanup(dependency_patch.stop)

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_recovery_lock_"
        )

        self.addCleanup(self.temp.cleanup)

        self.lock_path = (
            Path(self.temp.name) / "test_worker.lock"
        )

        path_patch = patch.object(
            locking,
            "DEFAULT_LOCK_PATH",
            self.lock_path
        )

        path_patch.start()

        self.addCleanup(path_patch.stop)

        environment = patch.dict(os.environ, {
            "FIREBASE_SYNC_ENABLED": "false",
            "FIREBASE_DEMO_ONLY": "true"
        })

        environment.start()

        self.addCleanup(environment.stop)


    def test_no_execution_lock_initially(self):

        self.assertIsNone(
            locking.get_current_execution_lock()
        )


    def test_execution_lock_required(self):

        with self.assertRaisesRegex(
            (PermissionError, RuntimeError),
            "WORKER_LOCK_OWNERSHIP_REQUIRED"
        ):

            locking.require_execution_lock()


    def test_no_recovery_owner_initially(self):

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )


    def test_recovery_owner_required(self):

        with self.assertRaisesRegex(
            (PermissionError, RuntimeError),
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        ):

            locking.require_recovery_execution_owner(
                ACTION
            )


    def test_no_record_owner_initially(self):

        self.assertIsNone(
            locking.get_current_record_owner()
        )


    def test_invalid_record_identifiers(self):

        for queue_id in (0, -1, True, "1", None):

            with self.subTest(queue_id=queue_id):

                with self.assertRaises(
                    (ValueError, PermissionError, RuntimeError)
                ):

                    locking.require_record_execution_owner(
                        queue_id
                    )


    def test_record_owner_required(self):

        with self.assertRaises(
            (PermissionError, RuntimeError)
        ):

            locking.require_record_execution_owner(1)


    def test_record_scope_without_lock_rejected(self):

        with self.assertRaises(
            (PermissionError, RuntimeError)
        ):

            with locking.record_execution_scope(1):

                self.fail(
                    "UNAUTHORIZED_RECORD_SCOPE_ENTERED"
                )


    def test_recovery_scope_without_lock_rejected(self):

        with patch.dict(sys.modules, {

            "app": types.ModuleType("app"),

            "app.services": types.ModuleType(
                "app.services"
            ),

            "app.services.sync_recovery_authorization":
                authorization_stub

        }):

            with patch.object(
                authorization_stub,
                "require_recovery_administrator",
                return_value=1
            ):

                with self.assertRaises(
                    (PermissionError, RuntimeError)
                ):

                    with locking.recovery_execution_scope(
                        ACTION
                    ):

                        self.fail(
                            "UNAUTHORIZED_RECOVERY_SCOPE_ENTERED"
                        )


    def test_other_thread_has_no_ownership(self):

        results = []

        def inspect_thread():

            results.append(
                locking.get_current_execution_lock()
            )

        thread = threading.Thread(
            target=inspect_thread
        )

        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())

        self.assertEqual(results, [None])


    def test_no_lock_file_created_by_rejections(self):

        with self.assertRaises(
            (PermissionError, RuntimeError)
        ):

            locking.require_execution_lock()

        self.assertFalse(self.lock_path.exists())


if __name__ == "__main__":

    unittest.main(verbosity=2)

