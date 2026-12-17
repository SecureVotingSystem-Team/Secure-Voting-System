import re

from app.extensions import db
from app.models import Vote, VoteSyncQueue, Election

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.vote_sync_security import (
    FICTIONAL_ELECTION_TITLE
)

EXPECTED_COLLECTION = "fictional_evm_receipts"


def build_evm_receipt_document(record_id):

    require_standalone_export_environment()

    if type(record_id) is not int or record_id <= 0:
        raise ValueError("INVALID_RECORD_ID")

    record = db.session.get(VoteSyncQueue, record_id)

    if record is None:
        raise ValueError("QUEUE_RECORD_NOT_FOUND")

    if record.status != "pending":
        raise PermissionError("RECORD_NOT_PENDING")

    vote = db.session.get(Vote, record.vote_id)

    if vote is None:
        raise ValueError("VOTE_NOT_FOUND")

    election = db.session.get(Election, vote.election_id)

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.title != FICTIONAL_ELECTION_TITLE:
        raise PermissionError("FICTIONAL_ELECTION_REQUIRED")

    from app.models import VoteSyncAuthorization, User

    authorization = VoteSyncAuthorization.query.filter_by(
        election_id=election.id
    ).one_or_none()

    if authorization is None:
        raise PermissionError("EXPORT_NOT_AUTHORIZED")

    if authorization.fictional_data_confirmed is not True:
        raise PermissionError("FICTIONAL_CONFIRMATION_REQUIRED")

    if authorization.export_enabled is not True:
        raise PermissionError("EXPORT_DISABLED")

    administrator = db.session.get(
        User, authorization.authorized_by
    )

    if administrator is None or administrator.role != "admin":
        raise PermissionError("INVALID_AUTHORIZER")

    if not administrator.username.startswith("fictional_"):
        raise PermissionError("FICTIONAL_ADMIN_REQUIRED")

    if not administrator.email.endswith("@example.invalid"):
        raise PermissionError("INVALID_ADMIN_EMAIL")

    if election.status not in {"active", "closed"}:
        raise PermissionError("INVALID_ELECTION_STATUS")

    if record.election_id != vote.election_id:
        raise ValueError("ELECTION_MISMATCH")

    if record.serial_number != vote.serial_number:
        raise ValueError("SERIAL_MISMATCH")

    if record.encrypted_candidate != vote.encrypted_candidate:
        raise ValueError("BALLOT_MISMATCH")

    pattern = rf"VOTE-{election.id}-[A-F0-9]{{16}}"

    if not re.fullmatch(pattern, vote.serial_number):
        raise ValueError("INVALID_SERIAL_NUMBER")

    return {
        "collection": EXPECTED_COLLECTION,
        "document_id": vote.serial_number,
        "document": {
            "fields": {
                "serial_number": {
                    "stringValue": vote.serial_number
                },
                "election_id": {
                    "integerValue": str(election.id)
                },
                "fictional_only": {
                    "booleanValue": True
                }
            }
        }
    }
def upload_evm_receipt(record_id):

    from app.services.synthetic_live_transport import (
        EXPECTED_BASE_URL
    )

    from app.services.digital_result_backup import (
        initialize_sync_client,
        classify_http_error
    )

    require_standalone_export_environment()

    receipt = build_evm_receipt_document(record_id)

    collection = receipt["collection"]
    document_id = receipt["document_id"]
    document = receipt["document"]

    if collection != EXPECTED_COLLECTION:
        raise PermissionError("INVALID_COLLECTION")

    collection_url = f"{EXPECTED_BASE_URL}/{collection}"

    document_name = (
        "projects/voting-system-ed7f5/"
        "databases/(default)/documents/"
        f"{collection}/{document_id}"
    )

    client = initialize_sync_client()

    try:

        if not client.sync_enabled:
            raise PermissionError("SYNC_DISABLED")

        if client.base_url != EXPECTED_BASE_URL:
            raise PermissionError("INVALID_DESTINATION")

        require_standalone_export_environment()

        response = client.session.post(
            collection_url,
            params={"documentId": document_id},
            json=document,
            timeout=client.timeout,
            allow_redirects=False
        )

        if response.status_code == 409:

            response = client.session.get(
                f"{collection_url}/{document_id}",
                timeout=client.timeout,
                allow_redirects=False
            )

            result = "ALREADY_EXISTS"

        else:

            result = "CREATED"

        if response.status_code != 200:
            raise classify_http_error(response.status_code)

        saved = response.json()

        if saved.get("name") != document_name:
            raise RuntimeError("DOCUMENT_NAME_MISMATCH")

        if saved.get("fields") != document["fields"]:
            raise RuntimeError("DOCUMENT_CONTENT_MISMATCH")

        return {
            "status": result,
            "document_id": document_id
        }

    finally:

        client.close()
