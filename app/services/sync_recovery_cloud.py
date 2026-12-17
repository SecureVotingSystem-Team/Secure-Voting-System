"""Administrator-approved read-only synthetic Firestore inspection."""

from app.services.sync_worker_lock import (
    require_recovery_execution_owner
)

from app.services.sync_recovery_approval import (
    consume_recovery_approval,
    require_approval_request
)

from app.services.sync_recovery_payload import (
    resolve_recovery_payload
)

from app.services.sync_recovery_comparison import (
    classify_remote_document
)

from app.services.digital_result_backup import (
    initialize_sync_client,
    validate_cloud_export_payload,
    build_collection_path
)

from app.services.firebase_rest import EXPECTED_PROJECT


RECOVERY_ACTION = "investigate_firebase_persistence_failure"

EXPECTED_BASE_URL = (
    "https://firestore.googleapis.com/v1/projects/"
    f"{EXPECTED_PROJECT}/databases/(default)/documents"
)


def inspect_remote_recovery_document(queue_id, approval):
    """Inspect one approved synthetic document without changing state."""
    raise RuntimeError("LEGACY_FIREBASE_RECOVERY_DISABLED")

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_QUEUE_ID")

    require_approval_request()

    owner = require_recovery_execution_owner(
        RECOVERY_ACTION
    )

    consume_recovery_approval(
        approval,
        queue_id
    )

    resolved = resolve_recovery_payload(queue_id)

    payload = validate_cloud_export_payload(
        resolved,
        queue_id
    )

    collection = build_collection_path(
        resolved["election_id"]
    )

    url = (
        f"{EXPECTED_BASE_URL}/"
        f"{collection}/{payload['serial_number']}"
    )

    client = None
    response = None

    try:

        client = initialize_sync_client()

        if (
            client.project_id != EXPECTED_PROJECT
            or client.database_id != "(default)"
            or client.base_url != EXPECTED_BASE_URL
            or client.sync_enabled is not False
        ):
            raise PermissionError(
                "RECOVERY_CLOUD_DESTINATION_REJECTED"
            )

        require_approval_request()

        if require_recovery_execution_owner(
            RECOVERY_ACTION
        ) is not owner:

            raise PermissionError(
                "RECOVERY_OWNERSHIP_CHANGED"
            )

        refreshed = resolve_recovery_payload(queue_id)

        if refreshed != resolved:

            raise PermissionError(
                "RECOVERY_PAYLOAD_CHANGED"
            )

        require_approval_request()

        if require_recovery_execution_owner(
            RECOVERY_ACTION
        ) is not owner:

            raise PermissionError(
                "RECOVERY_OWNERSHIP_CHANGED"
            )

        try:

            response = client.session.get(
                url,
                timeout=15,
                allow_redirects=False
            )

        except Exception:

            raise RuntimeError(
                "RECOVERY_CLOUD_REQUEST_FAILED"
            ) from None

        if getattr(response, "url", None) != url:

            raise RuntimeError(
                "RECOVERY_CLOUD_RESPONSE_URL_MISMATCH"
            )

        status_code = response.status_code

        document = None

        if type(status_code) is int and status_code in (200, 404):

            try:
                document = response.json()
            except Exception:
                document = None

        result = classify_remote_document(
            resolved,
            queue_id,
            status_code,
            document
        )

        require_approval_request()

        if require_recovery_execution_owner(
            RECOVERY_ACTION
        ) is not owner:

            raise PermissionError(
                "RECOVERY_OWNERSHIP_CHANGED"
            )

        if resolve_recovery_payload(queue_id) != resolved:

            raise PermissionError(
                "RECOVERY_PAYLOAD_CHANGED"
            )

        return result

    finally:

        try:
            if response is not None:
                response.close()
        finally:
            if client is not None:
                client.close()
