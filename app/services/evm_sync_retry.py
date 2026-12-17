from datetime import datetime, timezone, timedelta

from requests.exceptions import Timeout, ConnectionError
from google.auth.exceptions import TransportError

from app.services.digital_result_backup import (
    DigitalResultSyncError
)


def classify_evm_retry(error):

    if isinstance(
        error,
        (Timeout, ConnectionError, TransportError)
    ):
        return "NETWORK_UNAVAILABLE"

    if isinstance(error, DigitalResultSyncError):

        if not error.retryable:
            return None

        code = error.code

        if code in {
            "NETWORK_UNAVAILABLE",
            "HTTP_408",
            "HTTP_429"
        }:
            return code

        if code.startswith("HTTP_"):

            status = code[5:]

            if status.isdigit():

                if 500 <= int(status) <= 599:
                    return "HTTP_5xx"

    return None


def calculate_retry_time(retry_count):

    if type(retry_count) is not int or retry_count < 1:
        raise ValueError("INVALID_RETRY_COUNT")

    delay = min(
        300,
        10 * (2 ** min(retry_count - 1, 5))
    )

    next_retry = datetime.now(
        timezone.utc
    ).replace(tzinfo=None) + timedelta(seconds=delay)

    return next_retry
