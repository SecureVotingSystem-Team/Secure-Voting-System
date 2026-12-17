import threading
import time

_LOCK = threading.Lock()
_STATE = {}
_UPDATED_AT = None


def publish_main_firebase_health(status):
    global _UPDATED_AT

    with _LOCK:
        _STATE.clear()
        _STATE.update({
            "synced": status.get("synced", 0),
            "blocked": status.get("blocked", 0),
            "pending": status.get("pending", 0),
            "retry_attempts": status.get("retry_attempts", 0),
            "retrying": status.get("retrying", False),
            "last_success": status.get("last_success"),
            "worker_running": status.get("worker_running", False)
        })

        _UPDATED_AT = time.monotonic()


def read_main_firebase_health():
    with _LOCK:
        result = dict(_STATE)

        result["available"] = _UPDATED_AT is not None

        result["worker_age_seconds"] = (
            None if _UPDATED_AT is None
            else round(time.monotonic() - _UPDATED_AT, 2)
        )

        return result
