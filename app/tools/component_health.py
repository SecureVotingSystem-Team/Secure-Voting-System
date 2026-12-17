"""Lightweight passive component health tracking."""

import json
import os
import time
import tempfile
import threading
from pathlib import Path
from datetime import datetime, timezone

HEALTH_DIR = (
    Path(__file__).resolve().parents[2]
    / "monitor_logs"
    / "components"
)

COMPONENTS = {
    "face_verification",
    "cctv",
    "chatbot",
}

VALID_STATUSES = {
    "healthy",
    "warning",
    "critical",
    "unknown",
}

_lock = threading.Lock()
_last_updates = {}


def record_component_health(component, status):
    """Record sanitized operational health without affecting requests."""

    if component not in COMPONENTS:
        return

    if status not in VALID_STATUSES:
        return

    temporary = None

    try:
        with _lock:
            now = time.monotonic()
            previous = _last_updates.get(component)

            if previous:
                old_status, old_time = previous

                if old_status == status and now - old_time < 10:
                    return

            HEALTH_DIR.mkdir(parents=True, exist_ok=True)

            payload = {
                "component": component,
                "status": status,
                "checked_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=HEALTH_DIR,
                delete=False,
            ) as file:
                temporary = Path(file.name)
                json.dump(payload, file)

            os.replace(
                temporary,
                HEALTH_DIR / f"{component}.json"
            )

            _last_updates[component] = (status, now)

    except Exception:
        # Monitoring must never interrupt application operation.
        pass

    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


FRESHNESS_SECONDS = {
    "face_verification": 300,
    "cctv": 30,
    "chatbot": 300,
}


def read_component_health(component):
    """Read recent, sanitized component health evidence."""

    unknown = {
        "status": "unknown",
        "message": "No recent operational health evidence.",
        "checked_at": None,
    }

    if component not in COMPONENTS:
        return unknown

    try:
        path = HEALTH_DIR / f"{component}.json"

        with path.open("rb") as file:
            raw = file.read(4097)

        if len(raw) > 4096:
            return unknown

        payload = json.loads(raw)

        if payload.get("component") != component:
            return unknown

        status = payload.get("status")

        if status not in VALID_STATUSES:
            return unknown

        checked_at = datetime.fromisoformat(
            payload["checked_at"]
        )

        age = (
            datetime.now(timezone.utc) - checked_at
        ).total_seconds()

        if age < -5 or age > FRESHNESS_SECONDS[component]:
            return unknown

        messages = {
            "healthy": "Recent component operation succeeded.",
            "warning": "Recent component operation encountered a failure.",
            "critical": "Recent component operation encountered a critical failure.",
            "unknown": "Component health is unavailable.",
        }

        return {
            "status": status,
            "message": messages[status],
            "checked_at": checked_at.isoformat(),
        }

    except Exception:
        return unknown
