"""Isolated cross-process locking and release protection tests."""

import sys
import unittest
import subprocess
import threading

from unittest.mock import patch

import test_recovery_ownership as ownership_tests


locking = ownership_tests.locking
ACTION = ownership_tests.ACTION

authorization_stub = (
    ownership_tests.authorization_stub
)


CHILD_CODE = """
import sys

sys.path.insert(0, sys.argv[1])

import test_recovery_ownership as ownership_tests

locking = ownership_tests.locking

lock = locking.SyncWorkerLock(
    lock_path=sys.argv[2]
)

acquired = lock.acquire()

try:
    print("ACQUIRED" if acquired else "BLOCKED")
finally:
    if acquired:
        lock.release()
"""


class RecoveryProcessLockTests(unittest.TestCase):

    setUp = ownership_tests.RecoveryOwnershipTests.setUp

    def acquire_lock(self):

        lock = locking.SyncWorkerLock(
            lock_path=self.lock_path
        )

        self.assertTrue(lock.acquire())

        self.addCleanup(lock.release)

        return lock

    def run_child(self):

        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                CHILD_CODE,
                str(ownership_tests.ROOT / "tests"),
                str(self.lock_path)
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False
        )

        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr
        )

        return result.stdout.strip()

    def test_independent_process_can_acquire(self):

        self.assertEqual(
            self.run_child(),
            "ACQUIRED"
        )

    def test_cross_process_contention_rejected(self):

        lock = self.acquire_lock()

        self.assertEqual(
            self.run_child(),
            "BLOCKED"
        )

        self.assertTrue(
            lock.is_owned_by_current_thread()
        )

    def test_cross_process_acquisition_after_release(self):

        lock = locking.SyncWorkerLock(
            lock_path=self.lock_path
        )

        self.assertTrue(lock.acquire())

        try:

            self.assertEqual(
                self.run_child(),
                "BLOCKED"
            )

        finally:

            lock.release()

        self.assertEqual(
            self.run_child(),
            "ACQUIRED"
        )

    def test_release_during_record_scope_rejected(self):

        lock = self.acquire_lock()

        with locking.record_execution_scope(1):

            with self.assertRaises(
                (
                    locking.SyncWorkerLockError,
                    PermissionError,
                    RuntimeError
                )
            ):

                lock.release()

            self.assertTrue(
                lock.is_owned_by_current_thread()
            )

            self.assertIsNotNone(
                locking.get_current_record_owner(1)
            )

    def test_release_during_recovery_scope_rejected(self):

        lock = self.acquire_lock()

        with patch.object(
            authorization_stub,
            "require_recovery_administrator",
            return_value=1
        ):

            with locking.recovery_execution_scope(ACTION):

                with self.assertRaises(
                    (
                        locking.SyncWorkerLockError,
                        PermissionError,
                        RuntimeError
                    )
                ):

                    lock.release()

                self.assertTrue(
                    lock.is_owned_by_current_thread()
                )

                self.assertIsNotNone(
                    locking.get_current_recovery_owner()
                )

    def test_other_thread_cannot_release_lock(self):

        lock = self.acquire_lock()

        results = []

        def attempt_release():

            try:

                lock.release()

                results.append("RELEASED")

            except (
                locking.SyncWorkerLockError,
                PermissionError,
                RuntimeError
            ):

                results.append("REJECTED")

            except Exception as exc:

                results.append(
                    type(exc).__name__
                )

        thread = threading.Thread(
            target=attempt_release
        )

        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())

        self.assertEqual(
            results,
            ["REJECTED"]
        )

        self.assertTrue(
            lock.is_owned_by_current_thread()
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)

