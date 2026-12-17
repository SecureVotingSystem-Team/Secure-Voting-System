
"""Read-only operational monitoring tools."""

import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import (
    Request,
    build_opener,
    HTTPRedirectHandler,
)

import psutil
from sqlalchemy import text

from app.extensions import db
from app.tools.component_health import read_component_health
from app.tools.firebase_health import check_combined_firebase_health


DATABASE_SLOW_THRESHOLD_MS = 500
HTTP_SLOW_THRESHOLD_MS = 2000

# This is the local Flask server, not a public website.
FLASK_HEALTH_URL = "http://127.0.0.1:5000/"


def check_database_health():
    """Measure database connectivity and response time."""

    started = time.perf_counter()

    try:
        db.session.execute(text("SELECT 1")).scalar()

        latency_ms = round(
            (time.perf_counter() - started) * 1000,
            2,
        )

        status = (
            "warning"
            if latency_ms >= DATABASE_SLOW_THRESHOLD_MS
            else "healthy"
        )

        return {
            "status": status,
            "latency_ms": latency_ms,
            "message": (
                "Database response is slow."
                if status == "warning"
                else "Database connectivity is working."
            ),
        }

    except Exception:
        # Never return database credentials or SQL errors.
        return {
            "status": "critical",
            "latency_ms": None,
            "message": "Database health check failed.",
        }

    finally:
        db.session.remove()


class NoRedirectHandler(HTTPRedirectHandler):
    """Do not follow redirects to login or external pages."""

    def redirect_request(
        self, req, fp, code, msg, headers, newurl
    ):
        return None


def check_flask_health():
    """Check the local Flask server using a read-only GET."""

    started = time.perf_counter()

    request = Request(
        FLASK_HEALTH_URL,
        headers={"User-Agent": "VotingSystemHealthMonitor/1.0"},
        method="GET",
    )

    opener = build_opener(NoRedirectHandler())

    try:
        with opener.open(request, timeout=3) as response:
            http_status = response.status

    except HTTPError as error:
        # 3xx, 4xx and 5xx are valid HTTP responses.
        http_status = error.code
        error.close()

    except (URLError, TimeoutError, OSError):
        return {
            "status": "critical",
            "http_status": None,
            "latency_ms": None,
            "message": "Flask HTTP check could not connect.",
        }

    latency_ms = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    if http_status >= 500:
        status = "critical"
        message = "Flask returned a server error."

    elif http_status == 404:
        status = "warning"
        message = (
            "Flask responded, but the checked path was not found."
        )

    elif latency_ms >= HTTP_SLOW_THRESHOLD_MS:
        status = "warning"
        message = "Flask HTTP response is slow."

    else:
        status = "healthy"
        message = "Flask HTTP server responded."

    return {
        "status": status,
        "http_status": http_status,
        "latency_ms": latency_ms,
        "message": message,
    }


def check_cpu_health():
    """Measure overall system CPU utilization."""

    try:
        usage = round(
            psutil.cpu_percent(interval=0.1),
            2,
        )

        status = "warning" if usage >= 85 else "healthy"

        return {
            "status": status,
            "usage_percent": usage,
            "message": (
                "CPU utilization is elevated."
                if status == "warning"
                else "CPU utilization is within threshold."
            ),
        }

    except Exception:
        return {
            "status": "unknown",
            "usage_percent": None,
            "message": "CPU measurement is unavailable.",
        }


def check_memory_health():
    """Measure overall system RAM utilization."""

    try:
        memory = psutil.virtual_memory()

        usage = round(memory.percent, 2)
        available_mb = round(
            memory.available / (1024 * 1024),
            2,
        )

        status = "warning" if usage >= 85 else "healthy"

        return {
            "status": status,
            "usage_percent": usage,
            "available_mb": available_mb,
            "message": (
                "Memory utilization is elevated."
                if status == "warning"
                else "Memory utilization is within threshold."
            ),
        }

    except Exception:
        return {
            "status": "unknown",
            "usage_percent": None,
            "available_mb": None,
            "message": "Memory measurement is unavailable.",
        }


def collect_system_health():
    """Collect approved, non-sensitive health measurements."""

    return {
        "checked_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "database": check_database_health(),
        "flask": check_flask_health(),
        "cpu": check_cpu_health(),
        "memory": check_memory_health(),
        "face_verification": read_component_health(
            "face_verification"
        ),
        "cctv": read_component_health("cctv"),
        "chatbot": read_component_health("chatbot"),
        "firebase_sync": check_combined_firebase_health(),
    }
