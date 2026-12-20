"""Per-election interprocess lock for SQLite cleanup and normal cloud exports."""
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
import os
import threading

class ElectionActivityBusy(RuntimeError):
    pass

_gate = threading.Lock()
_active = set()

@contextmanager
def election_activity(database, election_id):
    if type(election_id) is not int or election_id <= 0:
        raise PermissionError("INVALID_ELECTION_ID")
    database = Path(database).resolve()
    if not database.is_file():
        raise PermissionError("Local database unavailable.")
    folder = database.parent / "election_activity_locks"
    folder.mkdir(exist_ok=True)
    path = folder / (database.name + "." + str(election_id) + ".lock")
    with _gate:
        if path in _active:
            raise ElectionActivityBusy("ELECTION_ACTIVITY_BUSY")
        _active.add(path)
    try:
        with path.open("a+b") as handle:
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ElectionActivityBusy("ELECTION_ACTIVITY_BUSY") from exc
            # Closing the descriptor releases the OS lock even on exceptions.
            yield
    finally:
        with _gate:
            _active.remove(path)

def current_database():
    from app.extensions import db
    url = db.engine.url
    if url.get_backend_name() != "sqlite" or not url.database or url.query:
        raise PermissionError("Local SQLite required.")
    return Path(url.database).resolve()

def guard_cloud_export(fn):
    @wraps(fn)
    def wrapped(election_id):
        from app.extensions import db
        from app.models import Election
        with election_activity(current_database(), election_id):
            # No exporter may use a stale ORM election after local deletion.
            db.session.rollback()
            if db.session.get(Election, election_id, populate_existing=True) is None:
                raise PermissionError("ELECTION_NOT_FOUND")
            return fn(election_id)
    return wrapped
