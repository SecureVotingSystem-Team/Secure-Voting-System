"""Persistent, fail-closed synchronization safety marker."""

import os
import stat

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_LATCH_PATH = (
    PROJECT_ROOT
    / "instance"
    / "firebase_sync_failure.latch"
)

MARKER_CONTENT = b"SYNC_SAFETY_MARKER_V1\n"


class SyncFailureLatchError(RuntimeError):

    pass


def get_failure_latch_reason(path=None):

    path = Path(
        DEFAULT_LATCH_PATH if path is None else path
    )

    try:

        parent = path.parent.stat()

        if not stat.S_ISDIR(parent.st_mode):

            return "SYNC_FAILURE_LATCH_UNAVAILABLE"

        try:

            path.lstat()

        except FileNotFoundError:

            return None

        return "UNRESOLVED_SYNC_FAILURE_LATCH"

    except Exception:

        return "SYNC_FAILURE_LATCH_UNAVAILABLE"


def create_failure_latch(path=None):

    path = Path(
        DEFAULT_LATCH_PATH if path is None else path
    )

    try:

        with path.open("xb") as marker:

            written = marker.write(MARKER_CONTENT)

            if written != len(MARKER_CONTENT):

                raise OSError("INCOMPLETE_MARKER_WRITE")

            marker.flush()

            os.fsync(marker.fileno())

    except FileExistsError:

        raise SyncFailureLatchError(
            "UNRESOLVED_SYNC_FAILURE_LATCH"
        ) from None

    except Exception:

        # Never remove a partially written safety marker.

        raise SyncFailureLatchError(
            "SYNC_FAILURE_LATCH_CREATION_FAILED"
        ) from None

    return True



# Owned markers are separate from permanent fallback markers.

import secrets
import threading

from dataclasses import dataclass


@dataclass(frozen=True)
class OwnedFailureLatch:

    path: Path
    token: str
    process_id: int
    owner_thread: object
    device: int
    inode: int
    record_owner: object


def owned_marker_content(token):

    return (
        "SYNC_OWNED_MARKER_V1:" + token + "\n"
    ).encode("ascii")


def create_owned_failure_latch(path=None):

    from app.services.sync_worker_lock import (
        get_current_record_owner
    )

    record_owner = get_current_record_owner()

    if record_owner is None:

        raise SyncFailureLatchError(
            "RECORD_EXECUTION_OWNERSHIP_REQUIRED"
        )

    path = Path(
        DEFAULT_LATCH_PATH if path is None else path
    ).absolute()

    token = secrets.token_hex(32)

    content = owned_marker_content(token)

    try:

        with path.open("xb") as marker:

            if marker.write(content) != len(content):

                raise OSError("INCOMPLETE_MARKER_WRITE")

            marker.flush()

            os.fsync(marker.fileno())

            identity = os.fstat(marker.fileno())

        return OwnedFailureLatch(
            path=path,
            token=token,
            process_id=os.getpid(),
            owner_thread=threading.current_thread(),
            device=identity.st_dev,
            inode=identity.st_ino,
            record_owner=record_owner
        )

    except FileExistsError:

        raise SyncFailureLatchError(
            "UNRESOLVED_SYNC_FAILURE_LATCH"
        ) from None

    except Exception:

        raise SyncFailureLatchError(
            "SYNC_FAILURE_LATCH_CREATION_FAILED"
        ) from None


def verify_owned_failure_latch(owner):

    if type(owner) is not OwnedFailureLatch:

        return False

    from app.services.sync_worker_lock import (
        get_current_record_owner
    )

    try:

        record_owner = get_current_record_owner()

    except Exception:

        return False

    if (
        record_owner is None
        or owner.record_owner is not record_owner
    ):

        return False

    if owner.process_id != os.getpid():

        return False

    if owner.owner_thread is not threading.current_thread():

        return False

    try:

        identity = owner.path.lstat()

        if not stat.S_ISREG(identity.st_mode):

            return False

        if (
            identity.st_dev != owner.device
            or identity.st_ino != owner.inode
        ):

            return False

        expected = owned_marker_content(owner.token)

        with owner.path.open("rb") as marker:

            opened = os.fstat(marker.fileno())

            if (
                opened.st_dev != owner.device
                or opened.st_ino != owner.inode
            ):

                return False

            return marker.read(
                len(expected) + 1
            ) == expected

    except Exception:

        return False


def clear_owned_failure_latch(owner):

    if not verify_owned_failure_latch(owner):

        raise SyncFailureLatchError(
            "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID"
        )

    try:

        owner.path.unlink()

    except Exception:

        raise SyncFailureLatchError(
            "SYNC_FAILURE_LATCH_CLEARANCE_FAILED"
        ) from None

    return True
