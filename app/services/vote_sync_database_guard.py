import hashlib

from types import MappingProxyType


TRIGGER_DEFINITIONS = MappingProxyType({

    "validate_vote_sync_authorization_insert": """
CREATE TRIGGER validate_vote_sync_authorization_insert
BEFORE INSERT ON vote_sync_authorizations
BEGIN

    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM users
        WHERE id = NEW.authorized_by
        AND role = 'admin'
    )
    THEN RAISE(ABORT, 'ADMIN_AUTHORIZATION_REQUIRED')
    END;

    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM elections
        WHERE id = NEW.election_id
        AND title = 'FICTIONAL CLOUD VOTING DEMO'
        AND status = 'draft'
    )
    THEN RAISE(ABORT, 'FICTIONAL_ELECTION_REQUIRED')
    END;

    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM votes
        WHERE election_id = NEW.election_id
    )
    THEN RAISE(ABORT, 'EXISTING_VOTES_NOT_ALLOWED')
    END;

    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM voter_participation
        WHERE election_id = NEW.election_id
    )
    THEN RAISE(ABORT, 'EXISTING_PARTICIPATION_NOT_ALLOWED')
    END;

    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM demo_elections
        WHERE election_id = NEW.election_id
    )
    THEN RAISE(ABORT, 'INCOMPATIBLE_DEMO_ELECTION')
    END;

    SELECT CASE WHEN NEW.fictional_data_confirmed != 1
        OR NEW.export_enabled != 1
    THEN RAISE(ABORT, 'EXPLICIT_CONFIRMATION_REQUIRED')
    END;

END
""".strip(),

    "protect_vote_sync_authorization_update": """
CREATE TRIGGER protect_vote_sync_authorization_update
BEFORE UPDATE ON vote_sync_authorizations
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZATION_UPDATE_BLOCKED');
END
""".strip(),

    "protect_vote_sync_authorization_delete": """
CREATE TRIGGER protect_vote_sync_authorization_delete
BEFORE DELETE ON vote_sync_authorizations
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZATION_DELETE_BLOCKED');
END
""".strip(),

    "validate_vote_sync_queue_insert": """
CREATE TRIGGER validate_vote_sync_queue_insert
BEFORE INSERT ON vote_sync_queue
BEGIN

    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM vote_sync_authorizations a
        JOIN users u ON u.id = a.authorized_by
        JOIN elections e ON e.id = a.election_id
        WHERE a.election_id = NEW.election_id
        AND a.fictional_data_confirmed = 1
        AND a.export_enabled = 1
        AND u.role = 'admin'
        AND e.title = 'FICTIONAL CLOUD VOTING DEMO'
        AND e.status = 'active'
    )
    THEN RAISE(ABORT, 'VOTE_EXPORT_NOT_AUTHORIZED')
    END;

    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM votes v
        WHERE v.id = NEW.vote_id
        AND v.election_id = NEW.election_id
        AND v.serial_number = NEW.serial_number
        AND v.encrypted_candidate = NEW.encrypted_candidate
    )
    THEN RAISE(ABORT, 'VOTE_QUEUE_MISMATCH')
    END;

    SELECT CASE WHEN NEW.status != 'pending'
        OR NEW.retry_count != 0
        OR NEW.next_retry_at IS NOT NULL
        OR NEW.last_error IS NOT NULL
        OR NEW.synced_at IS NOT NULL
    THEN RAISE(ABORT, 'INVALID_INITIAL_QUEUE_STATE')
    END;

END
""".strip(),

    "protect_vote_sync_queue_identity": """
CREATE TRIGGER protect_vote_sync_queue_identity
BEFORE UPDATE ON vote_sync_queue
WHEN NEW.id IS NOT OLD.id
    OR NEW.vote_id IS NOT OLD.vote_id
    OR NEW.election_id IS NOT OLD.election_id
    OR NEW.serial_number IS NOT OLD.serial_number
    OR NEW.encrypted_candidate IS NOT OLD.encrypted_candidate
    OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'QUEUE_IDENTITY_UPDATE_BLOCKED');
END
""".strip(),

    "protect_vote_sync_queue_delete": """
CREATE TRIGGER protect_vote_sync_queue_delete
BEFORE DELETE ON vote_sync_queue
BEGIN
    SELECT RAISE(ABORT, 'QUEUE_DELETE_BLOCKED');
END
""".strip(),

    "protect_queued_vote_update": """
CREATE TRIGGER protect_queued_vote_update
BEFORE UPDATE ON votes
WHEN EXISTS (
    SELECT 1 FROM vote_sync_queue
    WHERE vote_id = OLD.id
)
BEGIN
    SELECT RAISE(ABORT, 'QUEUED_VOTE_UPDATE_BLOCKED');
END
""".strip(),

    "protect_queued_vote_delete": """
CREATE TRIGGER protect_queued_vote_delete
BEFORE DELETE ON votes
WHEN EXISTS (
    SELECT 1 FROM vote_sync_queue
    WHERE vote_id = OLD.id
)
BEGIN
    SELECT RAISE(ABORT, 'QUEUED_VOTE_DELETE_BLOCKED');
END
""".strip(),


    "protect_authorized_candidate_insert": """
CREATE TRIGGER protect_authorized_candidate_insert
BEFORE INSERT ON candidates
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = NEW.election_id
)
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZED_CANDIDATE_INSERT_BLOCKED');
END
""".strip(),

    "protect_authorized_candidate_update": """
CREATE TRIGGER protect_authorized_candidate_update
BEFORE UPDATE ON candidates
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = OLD.election_id
       OR election_id = NEW.election_id
)
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZED_CANDIDATE_UPDATE_BLOCKED');
END
""".strip(),

    "protect_authorized_candidate_delete": """
CREATE TRIGGER protect_authorized_candidate_delete
BEFORE DELETE ON candidates
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = OLD.election_id
)
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZED_CANDIDATE_DELETE_BLOCKED');
END
""".strip(),

    "protect_authorized_election_update": """
CREATE TRIGGER protect_authorized_election_update
BEFORE UPDATE ON elections
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = OLD.id
)
AND (
    NEW.id IS NOT OLD.id
    OR NEW.title IS NOT OLD.title
    OR NEW.description IS NOT OLD.description
    OR NEW.start_date IS NOT OLD.start_date
    OR NEW.end_date IS NOT OLD.end_date
    OR NEW.created_at IS NOT OLD.created_at
)
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZED_ELECTION_UPDATE_BLOCKED');
END
""".strip(),

    "protect_authorized_election_delete": """
CREATE TRIGGER protect_authorized_election_delete
BEFORE DELETE ON elections
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = OLD.id
)
BEGIN
    SELECT RAISE(ABORT, 'AUTHORIZED_ELECTION_DELETE_BLOCKED');
END
""".strip(),

    "validate_authorized_election_status": """
CREATE TRIGGER validate_authorized_election_status
BEFORE UPDATE OF status ON elections
WHEN EXISTS (
    SELECT 1 FROM vote_sync_authorizations
    WHERE election_id = OLD.id
)
AND NOT (
    NEW.status IS OLD.status
    OR (
        OLD.status = 'draft'
        AND NEW.status IN ('active', 'closed')
    )
    OR (
        OLD.status = 'active'
        AND NEW.status = 'closed'
    )
)
BEGIN
    SELECT RAISE(ABORT, 'INVALID_AUTHORIZED_STATUS_TRANSITION');
END
""".strip(),
    'protect_vote_sync_terminal_state': "CREATE TRIGGER protect_vote_sync_terminal_state\nBEFORE UPDATE ON vote_sync_queue\nWHEN OLD.status IN ('synced', 'failed')\nBEGIN\n    SELECT RAISE(\n        ABORT,\n        'TERMINAL_QUEUE_UPDATE_BLOCKED'\n    );\nEND",
    'validate_vote_sync_retry_transition': "CREATE TRIGGER validate_vote_sync_retry_transition\nBEFORE UPDATE ON vote_sync_queue\nWHEN OLD.status = 'pending'\nAND NEW.status = 'pending'\nBEGIN\n    SELECT CASE WHEN\n        typeof(NEW.retry_count) != 'integer'\n        OR NEW.retry_count != OLD.retry_count + 1\n        OR NEW.retry_count > 2147483647\n        OR NEW.synced_at IS NOT NULL\n        OR NEW.next_retry_at IS NULL\n        OR julianday(NEW.next_retry_at) IS NULL\n        OR NEW.last_error IS NULL\n        OR NOT (\n            NEW.last_error IN (\n                'NETWORK_UNAVAILABLE',\n                'HTTP_408',\n                'HTTP_429'\n            )\n            OR NEW.last_error GLOB 'HTTP_5[0-9][0-9]'\n        )\n    THEN RAISE(\n        ABORT,\n        'INVALID_QUEUE_RETRY_TRANSITION'\n    )\n    END;\nEND",
    'validate_vote_sync_terminal_transition': "CREATE TRIGGER validate_vote_sync_terminal_transition\nBEFORE UPDATE ON vote_sync_queue\nWHEN OLD.status = 'pending'\nAND NEW.status IN ('synced', 'failed')\nBEGIN\n\n    SELECT CASE WHEN\n        NEW.retry_count != OLD.retry_count\n        OR NEW.next_retry_at IS NOT NULL\n    THEN RAISE(\n        ABORT,\n        'INVALID_TERMINAL_QUEUE_METADATA'\n    )\n    END;\n\n    SELECT CASE WHEN\n        NEW.status = 'synced'\n        AND (\n            NEW.synced_at IS NULL\n            OR julianday(NEW.synced_at) IS NULL\n            OR NEW.last_error IS NOT NULL\n        )\n    THEN RAISE(\n        ABORT,\n        'INVALID_SYNCED_QUEUE_STATE'\n    )\n    END;\n\n    SELECT CASE WHEN\n        NEW.status = 'failed'\n        AND (\n            NEW.synced_at IS NOT NULL\n            OR NEW.last_error IS NULL\n            OR length(NEW.last_error) NOT BETWEEN 1 AND 80\n            OR NEW.last_error NOT GLOB '[A-Z]*'\n            OR NEW.last_error GLOB '*[^A-Z0-9_]*'\n            OR NEW.last_error IN (\n                'NETWORK_UNAVAILABLE',\n                'HTTP_408',\n                'HTTP_429'\n            )\n            OR NEW.last_error GLOB 'HTTP_5[0-9][0-9]'\n        )\n    THEN RAISE(\n        ABORT,\n        'INVALID_FAILED_QUEUE_STATE'\n    )\n    END;\n\nEND",
})


EXPECTED_TRIGGER_SHA256 = MappingProxyType({
    name: hashlib.sha256(
        definition.encode("utf-8")
    ).hexdigest()
    for name, definition in TRIGGER_DEFINITIONS.items()
})


def verify_vote_sync_triggers(connection):

    existing = dict(connection.execute(
        "SELECT name, sql FROM sqlite_master "
        "WHERE type = 'trigger'"
    ).fetchall())

    for name, expected in EXPECTED_TRIGGER_SHA256.items():

        definition = existing.get(name)

        if not isinstance(definition, str):
            raise RuntimeError("VOTE_SYNC_TRIGGER_MISSING")

        actual = hashlib.sha256(
            definition.encode("utf-8")
        ).hexdigest()

        if actual != expected:
            raise RuntimeError(
                "VOTE_SYNC_TRIGGER_DEFINITION_MISMATCH"
            )

    return True
