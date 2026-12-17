from datetime import datetime, timedelta


RETRYABLE_ERROR_CODES = frozenset(
    {
        "NETWORK_UNAVAILABLE",
        "HTTP_408",
        "HTTP_429"
    }
    | {
        f"HTTP_{code}"
        for code in range(500, 600)
    }
)


def validate_retryable_error_code(error_code):

    if (
        not isinstance(error_code, str)
        or error_code not in RETRYABLE_ERROR_CODES
    ):

        raise ValueError("NONRETRYABLE_SYNC_ERROR")

    return error_code


INITIAL_RETRY_SECONDS = 30

MAX_RETRY_SECONDS = 1800


def calculate_retry_delay(retry_count):

    if type(retry_count) is not int:

        raise ValueError(
            "INVALID_RETRY_COUNT"
        )

    if retry_count < 1:

        raise ValueError(
            "INVALID_RETRY_COUNT"
        )

    exponent = min(retry_count - 1, 6)

    return min(
        INITIAL_RETRY_SECONDS * (2 ** exponent),
        MAX_RETRY_SECONDS
    )


def calculate_next_retry_at(
    retry_count,
    now=None
):

    if now is None:

        now = datetime.now()

    if not isinstance(now, datetime):

        raise ValueError(
            "INVALID_RETRY_TIMESTAMP"
        )

    if now.tzinfo is not None:

        raise ValueError(
            "NAIVE_LOCAL_TIMESTAMP_REQUIRED"
        )

    delay = calculate_retry_delay(
        retry_count
    )

    return now + timedelta(
        seconds=delay
    )


def is_retry_due(
    next_retry_at,
    now=None
):

    if now is None:

        now = datetime.now()

    if not isinstance(now, datetime):

        raise ValueError(
            "INVALID_CURRENT_TIMESTAMP"
        )

    if now.tzinfo is not None:

        raise ValueError(
            "NAIVE_LOCAL_TIMESTAMP_REQUIRED"
        )

    if next_retry_at is None:

        return True

    if not isinstance(
        next_retry_at,
        datetime
    ):

        raise ValueError(
            "INVALID_RETRY_TIMESTAMP"
        )

    if next_retry_at.tzinfo is not None:

        raise ValueError(
            "NAIVE_LOCAL_TIMESTAMP_REQUIRED"
        )

    return next_retry_at <= now
