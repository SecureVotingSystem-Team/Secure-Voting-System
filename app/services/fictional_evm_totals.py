from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.evm_candidate_totals import (
    calculate_evm_candidate_totals
)

from app.extensions import db
from app.models import Election, VoteSyncAuthorization

EXPECTED_COLLECTION = "fictional_evm_candidate_totals"

EXPECTED_CANDIDATES = {
    "Fictional Candidate A",
    "Fictional Candidate B",
    "Fictional Candidate C"
}


def build_evm_totals_document(election_id):

    require_standalone_export_environment()

    election = db.session.get(Election, election_id)

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if election.title != "FICTIONAL CLOUD VOTING DEMO":
        raise PermissionError("INVALID_ELECTION")

    authorization = VoteSyncAuthorization.query.filter_by(
        election_id=election_id
    ).one_or_none()

    if authorization is None:
        raise PermissionError("EXPORT_NOT_AUTHORIZED")

    if not authorization.fictional_data_confirmed:
        raise PermissionError("FICTIONAL_CONFIRMATION_REQUIRED")

    if not authorization.export_enabled:
        raise PermissionError("EXPORT_DISABLED")

    result = calculate_evm_candidate_totals(election_id)

    counts = {
        item["candidate_name"]: item["total_votes"]
        for item in result["candidate_totals"]
    }

    if set(counts) != EXPECTED_CANDIDATES:
        raise ValueError("INVALID_CANDIDATE_SET")

    if any(0 < count < 3 for count in counts.values()):
        raise PermissionError("SMALL_RESULT_GROUP")

    if sum(count > 0 for count in counts.values()) < 2:
        raise PermissionError("INSUFFICIENT_RESULT_DIVERSITY")

    fields = {
        "election_id": {
            "integerValue": str(election_id)
        },
        "total_votes": {
            "integerValue": str(result["total_votes"])
        },
        "fictional_only": {
            "booleanValue": True
        },
        "candidate_totals": {
            "mapValue": {
                "fields": {
                    name: {"integerValue": str(count)}
                    for name, count in counts.items()
                }
            }
        }
    }

    return {
        "collection": EXPECTED_COLLECTION,
        "document_id": f"ELECTION-{election_id}-FINAL",
        "document": {"fields": fields}
    }


def upload_evm_totals(election_id):

    from app.services.synthetic_live_transport import (
        EXPECTED_BASE_URL
    )

    from app.services.digital_result_backup import (
        initialize_sync_client,
        classify_http_error
    )

    require_standalone_export_environment()

    snapshot = build_evm_totals_document(election_id)

    collection = snapshot["collection"]
    document_id = snapshot["document_id"]
    document = snapshot["document"]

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

            require_standalone_export_environment()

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
