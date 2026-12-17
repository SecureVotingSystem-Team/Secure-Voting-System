from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.synthetic_firebase_transport import (
    build_firestore_document,
    verify_firestore_document,
    build_document_destination
)

from app.services.vote_sync_demo_payload import (
    validate_synthetic_payload
)

from app.services.sync_retry_policy import (
    is_retry_due
)

from app.services.digital_result_backup import (
    DigitalResultSyncError,
    classify_http_error,
    initialize_sync_client
)

from requests.exceptions import (
    Timeout,
    ConnectionError,
    RequestException
)

from google.auth.exceptions import (
    RefreshError,
    TransportError
)


EXPECTED_BASE_URL = (
    "https://firestore.googleapis.com/v1/projects/"
    "voting-system-ed7f5/databases/(default)/documents"
)

EXPECTED_COLLECTION = "fictional_voting_results"


def resolve_export_payload(record_id):

    require_standalone_export_environment()

    if type(record_id) is not int or record_id <= 0:
        raise ValueError("INVALID_RECORD_ID")

    record = db.session.get(
        SyntheticResultOutbox,
        record_id,
        populate_existing=True
    )

    if record is None:
        raise ValueError("SYNTHETIC_RECORD_NOT_FOUND")

    if record.status != "pending":
        raise PermissionError("RECORD_NOT_PENDING")

    if not is_retry_due(record.next_retry_at):
        raise PermissionError("RETRY_NOT_DUE")

    return validate_synthetic_payload({
        "serial_number": record.serial_number,
        "candidate_name": record.candidate_name
    })


def revalidate_export_payload(record_id, expected):

    db.session.rollback()

    try:

        fresh = resolve_export_payload(record_id)

        if fresh != expected:
            raise PermissionError(
                "EXPORT_PAYLOAD_CHANGED"
            )

    finally:

        db.session.rollback()

    require_standalone_export_environment()

    return True


def verify_cloud_response(response, payload, document_name):

    try:

        document = response.json()

    except ValueError:

        raise DigitalResultSyncError(
            "INVALID_CLOUD_RESPONSE",
            blocked=True
        ) from None

    if not verify_firestore_document(document, payload):

        raise DigitalResultSyncError(
            "CLOUD_DOCUMENT_CONFLICT",
            blocked=True
        )

    if document.get("name") != document_name:

        raise DigitalResultSyncError(
            "CLOUD_DOCUMENT_NAME_MISMATCH",
            blocked=True
        )

    return True


def upload_synthetic_record(record_id):

    payload = resolve_export_payload(record_id)

    destination = build_document_destination(payload)

    if destination["collection"] != EXPECTED_COLLECTION:

        raise PermissionError(
            "UNEXPECTED_CLOUD_COLLECTION"
        )

    document_id = destination["document_id"]

    firestore_document = build_firestore_document(
        payload
    )

    document_name = (
        "projects/voting-system-ed7f5/"
        "databases/(default)/documents/"
        f"{EXPECTED_COLLECTION}/{document_id}"
    )

    client = initialize_sync_client()

    try:

        if not client.sync_enabled:

            raise PermissionError(
                "FIREBASE_SYNC_DISABLED"
            )

        if client.base_url != EXPECTED_BASE_URL:

            raise PermissionError(
                "UNEXPECTED_FIREBASE_DESTINATION"
            )

        collection_url = (
            f"{EXPECTED_BASE_URL}/"
            f"{EXPECTED_COLLECTION}"
        )

        revalidate_export_payload(
            record_id,
            payload
        )

        if not client.sync_enabled:
            raise PermissionError(
                "FIREBASE_SYNC_DISABLED"
            )

        response = client.session.post(
            collection_url,
            params={"documentId": document_id},
            json=firestore_document,
            timeout=client.timeout,
            allow_redirects=False
        )

        if response.status_code == 200:

            verify_cloud_response(
                response,
                payload,
                document_name
            )

            return "CREATED"

        if response.status_code == 409:

            revalidate_export_payload(
                record_id,
                payload
            )

            if not client.sync_enabled:
                raise PermissionError(
                    "FIREBASE_SYNC_DISABLED"
                )

            existing = client.session.get(
                f"{collection_url}/{document_id}",
                timeout=client.timeout,
                allow_redirects=False
            )

            if existing.status_code != 200:

                raise classify_http_error(
                    existing.status_code
                )

            verify_cloud_response(
                existing,
                payload,
                document_name
            )

            return "ALREADY_EXISTS"

        raise classify_http_error(
            response.status_code
        )

    except (Timeout, ConnectionError, TransportError):

        raise DigitalResultSyncError(
            "NETWORK_UNAVAILABLE",
            retryable=True
        ) from None

    except RefreshError:

        raise DigitalResultSyncError(
            "AUTHENTICATION_FAILED",
            blocked=True
        ) from None

    except RequestException:

        raise DigitalResultSyncError(
            "HTTP_REQUEST_FAILED",
            blocked=True
        ) from None

    finally:

        client.close()
