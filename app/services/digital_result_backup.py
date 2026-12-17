import re
import secrets
import os

from requests.exceptions import (
    Timeout,
    ConnectionError,
    RequestException
)

from google.auth.exceptions import (
    RefreshError,
    TransportError
)

from app.services.firebase_rest import FirebaseRESTClient

from app.services.sync_database_guard import (
    verify_sync_database_protection,
    SyncDatabaseProtectionError
)



COLLECTION_NAME = "digital_voting_results"

SERIAL_PATTERN = re.compile(r"DEMO_[A-F0-9]{64}")




class DigitalResultSyncError(RuntimeError):

    def __init__(self, code, retryable=False, blocked=False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.blocked = blocked


def classify_http_error(status_code):

    if status_code in (408, 429) or 500 <= status_code <= 599:
        return DigitalResultSyncError(
            f"HTTP_{status_code}",
            retryable=True
        )

    if status_code in (401, 403):
        return DigitalResultSyncError(
            f"HTTP_{status_code}",
            blocked=True
        )

    return DigitalResultSyncError(
        f"HTTP_{status_code}"
    )


def generate_demo_serial():
    return "DEMO_" + secrets.token_hex(32).upper()


def validate_demo_result(
    serial_number,
    candidate_name,
    election_id
):
    if not isinstance(serial_number, str):
        raise ValueError("Invalid serial number")

    if not SERIAL_PATTERN.fullmatch(serial_number):
        raise ValueError("Invalid demonstration serial")

    if not isinstance(candidate_name, str):
        raise ValueError("Invalid candidate name")

    candidate_name = candidate_name.strip()

    if not candidate_name or len(candidate_name) > 250:
        raise ValueError("Invalid candidate name length")

    if any(ord(char) < 32 or ord(char) == 127
           for char in candidate_name):
        raise ValueError("Invalid candidate name characters")

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("Invalid election ID")

    return {
        "serial_number": serial_number,
        "candidate_name": candidate_name
    }


def build_collection_path(election_id):

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("Invalid election ID")

    return (
        f"demo_elections/{election_id}/"
        f"{COLLECTION_NAME}"
    )







def require_upload_execution_lock(queue_id, owner):

    from app.services.sync_worker_lock import (
        get_current_execution_lock,
        get_current_record_owner
    )

    try:

        execution_lock = get_current_execution_lock()

    except Exception:

        execution_lock = None

    if execution_lock is None:

        raise DigitalResultSyncError(
            "WORKER_LOCK_OWNERSHIP_REQUIRED",
            blocked=True
        )

    try:

        record_owner = get_current_record_owner(queue_id)

    except Exception:

        record_owner = None

    if (
        type(queue_id) is not int
        or queue_id <= 0
        or record_owner is None
    ):

        raise DigitalResultSyncError(
            "RECORD_EXECUTION_OWNERSHIP_REQUIRED",
            blocked=True
        )

    if getattr(owner, "record_owner", None) is not record_owner:

        raise DigitalResultSyncError(
            "SYNC_FAILURE_LATCH_OWNERSHIP_INVALID",
            blocked=True
        )

    return execution_lock


def enforce_sync_safety(queue_id, *, owner=None):

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", "false"
    ).lower() != "true":

        raise DigitalResultSyncError(
            "SYNC_DISABLED",
            blocked=True
        )

    if os.getenv(
        "FIREBASE_DEMO_ONLY", "false"
    ).lower() != "true":

        raise DigitalResultSyncError(
            "DEMO_MODE_REQUIRED",
            blocked=True
        )

    if type(queue_id) is not int or queue_id <= 0:

        raise DigitalResultSyncError(
            "INVALID_QUEUE_ID",
            blocked=True
        )

    from app.services.sync_pause_guard import (
        get_marker_pause_reason
    )

    if owner is None:

        raise DigitalResultSyncError(
            "SYNC_FAILURE_LATCH_OWNERSHIP_REQUIRED",
            blocked=True
        )

    require_upload_execution_lock(queue_id, owner)

    marker_reason = get_marker_pause_reason(owner)

    if marker_reason is not None:

        raise DigitalResultSyncError(
            marker_reason,
            blocked=True
        )

    from app.services.demo_result_queue import (
        resolve_demo_queue_payload
    )

    try:

        verify_sync_database_protection()

    except SyncDatabaseProtectionError:

        raise DigitalResultSyncError(
            "DATABASE_PROTECTION_FAILED",
            blocked=True
        ) from None

    except Exception:

        raise DigitalResultSyncError(
            "DATABASE_PROTECTION_CHECK_FAILED",
            blocked=True
        ) from None

    from app.services.sync_pause_guard import (
        get_persistent_pause_reason
    )

    from app.services.sync_queue_state import (
        get_pending_record
    )

    from app.services.sync_retry_policy import (
        is_retry_due
    )

    try:

        pause_reason = get_persistent_pause_reason(owner)

    except SyncDatabaseProtectionError:

        raise DigitalResultSyncError(
            "DATABASE_PROTECTION_FAILED",
            blocked=True
        ) from None

    except Exception:

        raise DigitalResultSyncError(
            "PERSISTENT_PAUSE_CHECK_FAILED",
            blocked=True
        ) from None

    if pause_reason is not None:

        raise DigitalResultSyncError(
            "PERSISTENT_SYNC_PAUSE",
            blocked=True
        )

    try:

        record = get_pending_record(queue_id)

        if not is_retry_due(record.next_retry_at):

            raise DigitalResultSyncError(
                "RETRY_NOT_DUE",
                blocked=True
            )

        return resolve_demo_queue_payload(queue_id)

    except (PermissionError, ValueError):

        raise DigitalResultSyncError(
            "QUEUE_AUTHORIZATION_REJECTED",
            blocked=True
        ) from None


def initialize_sync_client():

    try:

        return FirebaseRESTClient()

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

    except (OSError, ValueError, RuntimeError):

        raise DigitalResultSyncError(
            "FIREBASE_CONFIGURATION_ERROR",
            blocked=True
        ) from None

    except Exception:

        raise DigitalResultSyncError(
            "FIREBASE_INITIALIZATION_FAILED",
            blocked=True
        ) from None



def validate_cloud_export_payload(resolved, queue_id):

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_EXPORT_QUEUE_ID")

    if type(resolved) is not dict:
        raise ValueError("INVALID_EXPORT_RECORD")

    if set(resolved) != {
        "queue_id", "election_id", "payload"
    }:
        raise ValueError("INVALID_EXPORT_RECORD_FIELDS")

    if (
        type(resolved["queue_id"]) is not int
        or resolved["queue_id"] != queue_id
    ):
        raise ValueError("EXPORT_QUEUE_ID_MISMATCH")

    payload = resolved["payload"]

    if type(payload) is not dict:
        raise ValueError("INVALID_CLOUD_PAYLOAD")

    if set(payload) != {
        "serial_number", "candidate_name"
    }:
        raise ValueError("UNAUTHORIZED_CLOUD_FIELDS")

    if type(payload["serial_number"]) is not str:
        raise ValueError("INVALID_EXPORT_SERIAL")

    if type(payload["candidate_name"]) is not str:
        raise ValueError("INVALID_EXPORT_CANDIDATE")

    validated = validate_demo_result(
        payload["serial_number"],
        payload["candidate_name"],
        resolved["election_id"]
    )

    if validated != payload:
        raise ValueError("NONCANONICAL_CLOUD_PAYLOAD")

    if validated["candidate_name"] not in {
        "Synthetic Candidate A",
        "Synthetic Candidate B",
        "Synthetic Candidate C"
    }:
        raise ValueError("NON_SYNTHETIC_CANDIDATE")

    return validated


def revalidate_transmission_safety(
    queue_id,
    election_id,
    expected_payload,
    *,
    owner=None
):

    from app.extensions import db

    from app.services.sync_pause_guard import (
        get_marker_pause_reason
    )

    require_upload_execution_lock(queue_id, owner)

    marker_reason = get_marker_pause_reason(owner)

    if marker_reason is not None:

        raise DigitalResultSyncError(
            marker_reason,
            blocked=True
        )

    try:

        expected = validate_cloud_export_payload(
            {
                "queue_id": queue_id,
                "election_id": election_id,
                "payload": expected_payload
            },
            queue_id
        )

    except (ValueError, TypeError, KeyError):

        raise DigitalResultSyncError(
            "CLOUD_PAYLOAD_VALIDATION_FAILED",
            blocked=True
        ) from None

    try:

        db.session.rollback()

    except Exception:

        raise DigitalResultSyncError(
            "DATABASE_PROTECTION_CHECK_FAILED",
            blocked=True
        ) from None

    try:

        fresh = enforce_sync_safety(
            queue_id,
            owner=owner
        )

        try:

            fresh_payload = validate_cloud_export_payload(
                fresh,
                queue_id
            )

        except (ValueError, TypeError, KeyError):

            raise DigitalResultSyncError(
                "CLOUD_PAYLOAD_VALIDATION_FAILED",
                blocked=True
            ) from None

        if (
            fresh["election_id"] != election_id
            or fresh_payload != expected
        ):

            raise DigitalResultSyncError(
                "CLOUD_PAYLOAD_VALIDATION_FAILED",
                blocked=True
            )

    except DigitalResultSyncError:

        raise

    except Exception:

        raise DigitalResultSyncError(
            "QUEUE_AUTHORIZATION_REJECTED",
            blocked=True
        ) from None

    finally:

        try:

            db.session.rollback()

        except Exception:

            raise DigitalResultSyncError(
                "DATABASE_PROTECTION_CHECK_FAILED",
                blocked=True
            ) from None

    require_upload_execution_lock(queue_id, owner)

    marker_reason = get_marker_pause_reason(owner)

    if marker_reason is not None:

        raise DigitalResultSyncError(
            marker_reason,
            blocked=True
        )

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", "false"
    ).lower() != "true":

        raise DigitalResultSyncError(
            "SYNC_DISABLED",
            blocked=True
        )

    if os.getenv(
        "FIREBASE_DEMO_ONLY", "false"
    ).lower() != "true":

        raise DigitalResultSyncError(
            "DEMO_MODE_REQUIRED",
            blocked=True
        )

    return True



def upload_demo_result(queue_id, *, owner=None):

    resolved = enforce_sync_safety(
        queue_id,
        owner=owner
    )

    try:
        payload = validate_cloud_export_payload(
            resolved,
            queue_id
        )

    except (ValueError, TypeError, KeyError):

        raise DigitalResultSyncError(
            "CLOUD_PAYLOAD_VALIDATION_FAILED",
            blocked=True
        ) from None

    election_id = resolved["election_id"]

    serial_number = payload["serial_number"]

    collection_path = build_collection_path(election_id)

    from app.services.sync_pause_guard import (
        get_marker_pause_reason
    )

    require_upload_execution_lock(queue_id, owner)

    marker_reason = get_marker_pause_reason(owner)

    if marker_reason is not None:

        raise DigitalResultSyncError(
            marker_reason,
            blocked=True
        )

    client = initialize_sync_client()

    try:
        if not client.sync_enabled:
            raise DigitalResultSyncError(
                "SYNC_DISABLED",
                blocked=True
            )

        collection_url = (
            f"{client.base_url}/{collection_path}"
        )

        firestore_payload = {
            "fields": {
                name: {"stringValue": value}
                for name, value in payload.items()
            }
        }

        require_upload_execution_lock(queue_id, owner)

        marker_reason = get_marker_pause_reason(owner)

        if marker_reason is not None:

            raise DigitalResultSyncError(
                marker_reason,
                blocked=True
            )

        revalidate_transmission_safety(
            queue_id,
            election_id,
            payload,
            owner=owner
        )

        response = client.session.post(
            collection_url,
            params={"documentId": serial_number},
            json=firestore_payload,
            timeout=client.timeout
        )

        if response.status_code == 200:
            return "CREATED"

        if response.status_code == 409:

            document_url = (
                f"{collection_url}/{serial_number}"
            )

            require_upload_execution_lock(queue_id, owner)

            marker_reason = get_marker_pause_reason(owner)

            if marker_reason is not None:

                raise DigitalResultSyncError(
                    marker_reason,
                    blocked=True
                )

            revalidate_transmission_safety(
                queue_id,
                election_id,
                payload,
                owner=owner
            )

            existing = client.session.get(
                document_url,
                timeout=client.timeout
            )

            if existing.status_code != 200:
                raise classify_http_error(
                    existing.status_code
                )

            existing_fields = existing.json().get("fields")

            if existing_fields == firestore_payload["fields"]:
                return "ALREADY_EXISTS"

            raise DigitalResultSyncError(
                "CLOUD_DOCUMENT_CONFLICT"
            )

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
