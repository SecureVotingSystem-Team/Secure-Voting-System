
"""Safe error classification for main Firebase synchronization."""

import re

from requests.exceptions import Timeout, ConnectionError, SSLError
from google.auth.exceptions import TransportError, RefreshError


def classify_main_firebase_error(error):
    from app.services.election_activity_lock import ElectionActivityBusy
    if isinstance(error, ElectionActivityBusy):
        return "retry", "ELECTION_ACTIVITY_BUSY"


    if isinstance(error, SSLError):
        return "blocked", "TLS_VERIFICATION_FAILED"

    if isinstance(error, (Timeout, ConnectionError, TransportError)):
        return "retry", "NETWORK_UNAVAILABLE"

    if isinstance(error, RefreshError):
        if getattr(error, "retryable", False):
            return "retry", "AUTH_TEMPORARILY_UNAVAILABLE"

        return "blocked", "AUTHENTICATION_FAILED"

    if isinstance(error, PermissionError):

        if str(error) == "ELECTION_NOT_CLOSED":
            return "waiting", "ELECTION_NOT_CLOSED"

        return "blocked", "EXPORT_NOT_PERMITTED"

    if isinstance(error, FileNotFoundError):
        return "blocked", "REQUIRED_FILE_MISSING"

    if isinstance(error, RuntimeError):

        message = str(error)

        match = re.fullmatch(
            r"FIREBASE_HTTP_([0-9]{3})",
            message
        )

        if match:

            status = int(match.group(1))

            if status in (408, 429) or 500 <= status <= 599:
                return "retry", f"HTTP_{status}"

            return "blocked", f"HTTP_{status}"

        if message in {
            "CLOUD_DOCUMENT_MISMATCH",
            "CLOUD_TOTALS_MISMATCH",
            "CLOUD_RECEIPT_MISMATCH",
            "CLOUD_DATA_MISMATCH"
        }:
            return "blocked", "CLOUD_DATA_MISMATCH"

        if message in {
            "MAIN_SYNC_DISABLED",
            "DEMO_ENVIRONMENT_BLOCKED",
            "REDIRECTED_CREDENTIAL_PATH",
            "CREDENTIAL_NOT_FOUND",
            "PROJECT_MISMATCH",
            "ACCOUNT_MISMATCH"
        }:
            return "blocked", "CONFIGURATION_ERROR"

    if isinstance(error, ValueError):
        return "blocked", "DATA_VALIDATION_FAILED"

    return "blocked", "UNCLASSIFIED_FAILURE"
