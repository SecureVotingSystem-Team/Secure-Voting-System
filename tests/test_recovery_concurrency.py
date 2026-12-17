"""Isolated execution lock lifecycle and concurrency tests."""

import unittest
import threading

from pathlib import Path
from unittest.mock import patch

import test_recovery_ownership as ownership_tests


locking = ownership_tests.locking
ACTION = ownership_tests.ACTION

authorization_stub = (
    ownership_tests.authorization_stub
)


class RecoveryConcurrencyTests(unittest.TestCase):

    setUp = ownership_tests.RecoveryOwnershipTests.setUp

    def acquire_lock(self):

        lock = locking.SyncWorkerLock(
            lock_path=self.lock_path
        )

        self.assertTrue(lock.acquire())

        self.addCleanup(lock.release)

        return lock

    def test_successful_lock_acquisition(self):

        lock = self.acquire_lock()

        self.assertTrue(
            lock.is_owned_by_current_thread()
        )

        self.assertTrue(self.lock_path.exists())

        self.assertIs(
            locking.get_current_execution_lock(),
            lock
        )

    def test_required_execution_lock(self):

        lock = self.acquire_lock()

        self.assertIs(
            locking.require_execution_lock(),
            lock
        )

    def test_duplicate_lock_rejected(self):

        self.acquire_lock()

        second = locking.SyncWorkerLock(
            lock_path=self.lock_path
        )

        acquired = second.acquire()

        if acquired:
            second.release()

        self.assertFalse(acquired)

    def test_wrong_lock_path_rejected(self):

        self.acquire_lock()

        wrong_path = (
            Path(self.temp.name) / "different.lock"
        )

        self.assertIsNone(
            locking.get_current_execution_lock(
                wrong_path
            )
        )

    def test_concurrent_thread_rejected(self):

        self.acquire_lock()

        results = []
        errors = []

        def attempt():

            second = locking.SyncWorkerLock(
                lock_path=self.lock_path
            )

            try:

                acquired = second.acquire()

                results.append(acquired)

                if acquired:
                    second.release()

            except Exception as exc:

                errors.append(type(exc).__name__)

        thread = threading.Thread(target=attempt)

        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results, [False])

    def test_other_thread_cannot_claim_ownership(self):

        lock = self.acquire_lock()

        results = []

        def inspect():

            results.append(
                lock.is_owned_by_current_thread()
            )

            results.append(
                locking.get_current_execution_lock()
            )

        thread = threading.Thread(target=inspect)

        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())

        self.assertEqual(results, [False, None])

    def test_record_scope_ownership(self):

        lock = self.acquire_lock()

        with locking.record_execution_scope(1):

            owner = (
                locking.require_record_execution_owner(1)
            )

            self.assertEqual(owner.queue_id, 1)

            self.assertIs(
                owner.execution_lock, lock
            )

            self.assertIs(
                locking.get_current_record_owner(1),
                owner
            )

        self.assertIsNone(
            locking.get_current_record_owner()
        )

    def test_wrong_record_owner_rejected(self):

        self.acquire_lock()

        with locking.record_execution_scope(1):

            self.assertIsNone(
                locking.get_current_record_owner(2)
            )

            with self.assertRaises(
                (PermissionError, RuntimeError)
            ):

                locking.require_record_execution_owner(2)

    def test_record_scope_exception_cleanup(self):

        self.acquire_lock()

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_TEST_EXCEPTION"
        ):

            with locking.record_execution_scope(1):

                raise RuntimeError(
                    "SYNTHETIC_TEST_EXCEPTION"
                )

        self.assertIsNone(
            locking.get_current_record_owner()
        )

    def test_recovery_scope_ownership(self):

        lock = self.acquire_lock()

        with patch.object(
            authorization_stub,
            "require_recovery_administrator",
            return_value=1
        ):

            with locking.recovery_execution_scope(ACTION):

                owner = (
                    locking.require_recovery_execution_owner(
                        ACTION
                    )
                )

                self.assertEqual(
                    owner.administrator_id, 1
                )

                self.assertEqual(owner.action, ACTION)

                self.assertIs(
                    owner.execution_lock, lock
                )

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )

    def test_record_blocks_recovery_scope(self):

        self.acquire_lock()

        with patch.object(
            authorization_stub,
            "require_recovery_administrator",
            return_value=1
        ):

            with locking.record_execution_scope(1):

                with self.assertRaises(
                    (PermissionError, RuntimeError)
                ):

                    with locking.recovery_execution_scope(
                        ACTION
                    ):

                        self.fail(
                            "CONCURRENT_RECOVERY_ALLOWED"
                        )

    def test_recovery_blocks_record_scope(self):

        self.acquire_lock()

        with patch.object(
            authorization_stub,
            "require_recovery_administrator",
            return_value=1
        ):

            with locking.recovery_execution_scope(ACTION):

                with self.assertRaises(
                    (PermissionError, RuntimeError)
                ):

                    with locking.record_execution_scope(1):

                        self.fail(
                            "CONCURRENT_RECORD_ALLOWED"
                        )

    def test_recovery_scope_exception_cleanup(self):

        self.acquire_lock()

        with patch.object(
            authorization_stub,
            "require_recovery_administrator",
            return_value=1
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_TEST_EXCEPTION"
            ):

                with locking.recovery_execution_scope(
                    ACTION
                ):

                    raise RuntimeError(
                        "SYNTHETIC_TEST_EXCEPTION"
                    )

        self.assertIsNone(
            locking.get_current_recovery_owner()
        )

    def test_lock_release_and_reacquisition(self):

        first = locking.SyncWorkerLock(
            lock_path=self.lock_path
        )

        self.assertTrue(first.acquire())

        try:

            self.assertTrue(
                first.is_owned_by_current_thread()
            )

        finally:

            first.release()

        self.assertIsNone(
            locking.get_current_execution_lock()
        )

        second = self.acquire_lock()

        self.assertTrue(
            second.is_owned_by_current_thread()
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)

