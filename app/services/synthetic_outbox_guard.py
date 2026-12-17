import hashlib

from types import MappingProxyType


TRIGGER_DEFINITIONS = MappingProxyType({

    "validate_synthetic_outbox_insert": """
CREATE TRIGGER validate_synthetic_outbox_insert
BEFORE INSERT ON synthetic_result_outbox
WHEN
    NEW.status IS NOT 'pending'
    OR NEW.retry_count IS NOT 0
    OR NEW.next_retry_at IS NOT NULL
    OR NEW.last_error IS NOT NULL
    OR NEW.synced_at IS NOT NULL
    OR julianday(NEW.created_at) IS NULL
BEGIN
    SELECT RAISE(
        ABORT,
        'INVALID_SYNTHETIC_INITIAL_STATE'
    );
END
""".strip(),

    "protect_synthetic_outbox_identity": """
CREATE TRIGGER protect_synthetic_outbox_identity
BEFORE UPDATE ON synthetic_result_outbox
WHEN
    NEW.id IS NOT OLD.id
    OR NEW.serial_number IS NOT OLD.serial_number
    OR NEW.candidate_name IS NOT OLD.candidate_name
    OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(
        ABORT,
        'SYNTHETIC_PAYLOAD_IMMUTABLE'
    );
END
""".strip(),

    "protect_synthetic_outbox_delete": """
CREATE TRIGGER protect_synthetic_outbox_delete
BEFORE DELETE ON synthetic_result_outbox
BEGIN
    SELECT RAISE(
        ABORT,
        'SYNTHETIC_OUTBOX_DELETE_BLOCKED'
    );
END
""".strip(),

    "protect_synthetic_outbox_terminal": """
CREATE TRIGGER protect_synthetic_outbox_terminal
BEFORE UPDATE ON synthetic_result_outbox
WHEN OLD.status IN ('synced', 'failed')
BEGIN
    SELECT RAISE(
        ABORT,
        'SYNTHETIC_TERMINAL_UPDATE_BLOCKED'
    );
END
""".strip(),

    "validate_synthetic_outbox_transition": """
CREATE TRIGGER validate_synthetic_outbox_transition
BEFORE UPDATE ON synthetic_result_outbox
WHEN OLD.status = 'pending'
BEGIN

    SELECT CASE
        WHEN NEW.status = 'pending'
        AND (
            NEW.retry_count IS NOT OLD.retry_count + 1
            OR NEW.retry_count > 2147483647
            OR NEW.next_retry_at IS NULL
            OR julianday(NEW.next_retry_at) IS NULL
            OR NEW.synced_at IS NOT NULL
            OR NEW.last_error IS NULL
            OR NOT (
                NEW.last_error IN (
                    'NETWORK_UNAVAILABLE',
                    'HTTP_408',
                    'HTTP_429'
                )
                OR NEW.last_error GLOB
                    'HTTP_5[0-9][0-9]'
            )
        )
        THEN RAISE(
            ABORT,
            'INVALID_SYNTHETIC_RETRY_TRANSITION'
        )
    END;

    SELECT CASE
        WHEN NEW.status IN ('synced', 'failed')
        AND (
            NEW.retry_count IS NOT OLD.retry_count
            OR NEW.next_retry_at IS NOT NULL
        )
        THEN RAISE(
            ABORT,
            'INVALID_SYNTHETIC_TERMINAL_METADATA'
        )
    END;

    SELECT CASE
        WHEN NEW.status = 'synced'
        AND (
            NEW.synced_at IS NULL
            OR julianday(NEW.synced_at) IS NULL
            OR NEW.last_error IS NOT NULL
        )
        THEN RAISE(
            ABORT,
            'INVALID_SYNTHETIC_SYNCED_STATE'
        )
    END;

    SELECT CASE
        WHEN NEW.status = 'failed'
        AND (
            NEW.synced_at IS NOT NULL
            OR NEW.last_error IS NULL
            OR length(NEW.last_error)
                NOT BETWEEN 1 AND 80
            OR NEW.last_error NOT GLOB '[A-Z]*'
            OR NEW.last_error GLOB '*[^A-Z0-9_]*'
            OR NEW.last_error IN (
                'NETWORK_UNAVAILABLE',
                'HTTP_408',
                'HTTP_429'
            )
            OR NEW.last_error GLOB
                'HTTP_5[0-9][0-9]'
        )
        THEN RAISE(
            ABORT,
            'INVALID_SYNTHETIC_FAILED_STATE'
        )
    END;

END
""".strip(),

})


EXPECTED_TRIGGER_SHA256 = MappingProxyType({

    name: hashlib.sha256(
        definition.encode("utf-8")
    ).hexdigest()

    for name, definition
    in TRIGGER_DEFINITIONS.items()

})


def verify_synthetic_outbox_triggers(connection):

    for name, expected_hash in (
        EXPECTED_TRIGGER_SHA256.items()
    ):

        row = connection.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'trigger' AND name = ?",
            (name,)
        ).fetchone()

        if row is None or not row[0]:
            raise RuntimeError(
                "MISSING_SYNTHETIC_TRIGGER:" + name
            )

        actual_hash = hashlib.sha256(
            row[0].encode("utf-8")
        ).hexdigest()

        if actual_hash != expected_hash:
            raise RuntimeError(
                "SYNTHETIC_TRIGGER_MISMATCH:" + name
            )

    return True
