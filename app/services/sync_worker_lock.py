import os
import errno
import msvcrt
import threading

from pathlib import Path


PROJECT_ROOT = Path(
    __file__
).resolve().parents[2]

DEFAULT_LOCK_PATH = (
    PROJECT_ROOT
    / "instance"
    / "firebase_sync_worker.lock"
)

_PROCESS_LOCK = threading.Lock()
_ACTIVE_LOCK = None


class SyncWorkerLockError(RuntimeError):

    pass


class SyncWorkerLock:

    def __init__(self, lock_path=None):

        self.lock_path = Path(
            lock_path
            if lock_path is not None
            else DEFAULT_LOCK_PATH
        ).resolve()

        self._file = None

        self._owns_process_lock = False

        self._locked = False
        self._owner_pid = None
        self._owner_thread = None


    def acquire(self):

        global _ACTIVE_LOCK

        if self._owns_process_lock:

            raise SyncWorkerLockError(
                "LOCK_ALREADY_ACQUIRED"
            )

        if not _PROCESS_LOCK.acquire(
            blocking=False
        ):

            return False

        self._owner_pid = os.getpid()
        self._owner_thread = threading.current_thread()
        self._owns_process_lock = True

        try:

            self.lock_path.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            self._file = self.lock_path.open(
                "a+b"
            )

            self._file.seek(0, os.SEEK_END)

            if self._file.tell() == 0:

                self._file.write(bytes([0]))

                self._file.flush()

            self._file.seek(0)

            try:

                msvcrt.locking(
                    self._file.fileno(),
                    msvcrt.LK_NBLCK,
                    1
                )

            except OSError as error:

                if (
                    error.errno in (
                        errno.EACCES,
                        errno.EAGAIN
                    )
                    or getattr(
                        error,
                        "winerror",
                        None
                    ) == 33
                ):

                    self.release()

                    return False

                raise

            self._locked = True
            _ACTIVE_LOCK = self

            return True

        except BaseException as error:

            self.release()

            if not isinstance(error, Exception):
                raise

            raise SyncWorkerLockError(
                "WORKER_LOCK_ACQUISITION_FAILED"
            ) from None


    def is_owned_by_current_thread(self):

        return (
            _ACTIVE_LOCK is self
            and self._owns_process_lock
            and self._locked
            and self._file is not None
            and not self._file.closed
            and self._owner_pid == os.getpid()
            and self._owner_thread is threading.current_thread()
        )


    def release(self):

        global _ACTIVE_LOCK

        recovery_owner = _ACTIVE_RECOVERY_OWNER

        if (
            recovery_owner is not None
            and recovery_owner.execution_lock is self
        ):

            raise SyncWorkerLockError(
                "RECOVERY_EXECUTION_ALREADY_ACTIVE"
            )

        record_owner = _ACTIVE_RECORD_OWNER

        if (
            record_owner is not None
            and record_owner.execution_lock is self
        ):

            raise SyncWorkerLockError(
                "RECORD_EXECUTION_ALREADY_ACTIVE"
            )

        if self._owns_process_lock:

            if (
                self._owner_pid != os.getpid()
                or self._owner_thread is not threading.current_thread()
            ):

                raise SyncWorkerLockError(
                    "WORKER_LOCK_OWNERSHIP_INVALID"
                )

        try:

            if self._file is not None:

                try:

                    if self._locked:

                        self._file.seek(0)

                        msvcrt.locking(
                            self._file.fileno(),
                            msvcrt.LK_UNLCK,
                            1
                        )

                finally:

                    self._file.close()

        finally:

            self._file = None

            self._locked = False

            if self._owns_process_lock:

                if _ACTIVE_LOCK is self:
                    _ACTIVE_LOCK = None

                self._owner_pid = None
                self._owner_thread = None
                self._owns_process_lock = False

                _PROCESS_LOCK.release()


    def __enter__(self):

        if not self.acquire():

            raise SyncWorkerLockError(
                "SYNC_WORKER_ALREADY_RUNNING"
            )

        return self


    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback
    ):

        self.release()

        return False



def get_current_execution_lock(lock_path=None):

    expected_path = Path(
        DEFAULT_LOCK_PATH
        if lock_path is None
        else lock_path
    ).resolve()

    lock = _ACTIVE_LOCK

    if lock is None:
        return None

    if not lock.is_owned_by_current_thread():
        return None

    if lock.lock_path != expected_path:
        return None

    return lock


def require_execution_lock(lock_path=None):

    lock = get_current_execution_lock(lock_path)

    if lock is None:

        raise SyncWorkerLockError(
            "WORKER_LOCK_OWNERSHIP_REQUIRED"
        )

    return lock



from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class RecordExecutionOwner:

    queue_id: int
    execution_lock: object
    process_id: int
    owner_thread: object


_ACTIVE_RECORD_OWNER = None


def get_current_record_owner(queue_id=None):

    owner = _ACTIVE_RECORD_OWNER

    if owner is None:

        return None

    if owner.process_id != os.getpid():

        return None

    if owner.owner_thread is not threading.current_thread():

        return None

    lock = get_current_execution_lock()

    if lock is None or lock is not owner.execution_lock:

        return None

    if queue_id is not None:

        if type(queue_id) is not int or queue_id <= 0:

            return None

        if owner.queue_id != queue_id:

            return None

    return owner


def require_record_execution_owner(queue_id):

    if type(queue_id) is not int or queue_id <= 0:

        raise SyncWorkerLockError(
            "INVALID_QUEUE_ID"
        )

    owner = get_current_record_owner(queue_id)

    if owner is None:

        raise SyncWorkerLockError(
            "RECORD_EXECUTION_OWNERSHIP_REQUIRED"
        )

    return owner


@contextmanager
def record_execution_scope(queue_id):

    global _ACTIVE_RECORD_OWNER

    if type(queue_id) is not int or queue_id <= 0:

        raise SyncWorkerLockError(
            "INVALID_QUEUE_ID"
        )

    lock = require_execution_lock()

    if _ACTIVE_RECOVERY_OWNER is not None:

        raise SyncWorkerLockError(
            "RECOVERY_EXECUTION_ALREADY_ACTIVE"
        )

    if _ACTIVE_RECORD_OWNER is not None:

        raise SyncWorkerLockError(
            "RECORD_EXECUTION_ALREADY_ACTIVE"
        )

    owner = RecordExecutionOwner(
        queue_id=queue_id,
        execution_lock=lock,
        process_id=os.getpid(),
        owner_thread=threading.current_thread()
    )

    _ACTIVE_RECORD_OWNER = owner

    try:

        yield owner

    finally:

        if _ACTIVE_RECORD_OWNER is owner:

            _ACTIVE_RECORD_OWNER = None



@dataclass(frozen=True)
class RecoveryExecutionOwner:

    administrator_id: int
    action: str
    execution_lock: object
    process_id: int
    owner_thread: object


_ACTIVE_RECOVERY_OWNER = None


def get_current_recovery_owner():

    owner = _ACTIVE_RECOVERY_OWNER

    if owner is None:
        return None

    if owner.process_id != os.getpid():
        return None

    if owner.owner_thread is not threading.current_thread():
        return None

    lock = get_current_execution_lock()

    if lock is None or lock is not owner.execution_lock:
        return None

    return owner


def require_recovery_execution_owner(action):

    from app.services.sync_recovery_authorization import (
        require_recovery_administrator
    )

    owner = get_current_recovery_owner()

    if owner is None:

        raise SyncWorkerLockError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

    if type(action) is not str or owner.action != action:

        raise SyncWorkerLockError(
            "RECOVERY_ACTION_OWNERSHIP_MISMATCH"
        )

    administrator_id = require_recovery_administrator(action)

    if (
        type(administrator_id) is not int
        or administrator_id != owner.administrator_id
    ):

        raise PermissionError(
            "RECOVERY_IDENTITY_MISMATCH"
        )

    if os.getenv("FIREBASE_SYNC_ENABLED", "").lower() != "false":

        raise SyncWorkerLockError(
            "RECOVERY_REQUIRES_SYNC_DISABLED"
        )

    if os.getenv("FIREBASE_DEMO_ONLY", "").lower() != "true":

        raise SyncWorkerLockError(
            "DEMO_MODE_REQUIRED"
        )

    if get_current_recovery_owner() is not owner:

        raise SyncWorkerLockError(
            "RECOVERY_EXECUTION_OWNERSHIP_REQUIRED"
        )

    if _ACTIVE_RECORD_OWNER is not None:

        raise SyncWorkerLockError(
            "RECORD_EXECUTION_ALREADY_ACTIVE"
        )

    return owner


@contextmanager
def recovery_execution_scope(action):

    global _ACTIVE_RECOVERY_OWNER

    from app.services.sync_recovery_authorization import (
        require_recovery_administrator
    )

    administrator_id = require_recovery_administrator(action)

    if type(administrator_id) is not int or administrator_id <= 0:

        raise PermissionError("INVALID_ADMIN_ID")

    if os.getenv("FIREBASE_SYNC_ENABLED", "").lower() != "false":

        raise SyncWorkerLockError(
            "RECOVERY_REQUIRES_SYNC_DISABLED"
        )

    if os.getenv("FIREBASE_DEMO_ONLY", "").lower() != "true":

        raise SyncWorkerLockError(
            "DEMO_MODE_REQUIRED"
        )

    lock = require_execution_lock()

    if _ACTIVE_RECORD_OWNER is not None:

        raise SyncWorkerLockError(
            "RECORD_EXECUTION_ALREADY_ACTIVE"
        )

    if _ACTIVE_RECOVERY_OWNER is not None:

        raise SyncWorkerLockError(
            "RECOVERY_EXECUTION_ALREADY_ACTIVE"
        )

    owner = RecoveryExecutionOwner(
        administrator_id=administrator_id,
        action=action,
        execution_lock=lock,
        process_id=os.getpid(),
        owner_thread=threading.current_thread()
    )

    _ACTIVE_RECOVERY_OWNER = owner

    try:

        yield owner

    finally:

        if _ACTIVE_RECOVERY_OWNER is owner:

            _ACTIVE_RECOVERY_OWNER = None
