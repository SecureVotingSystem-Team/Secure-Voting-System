import hashlib
import json

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)


EXPECTED_COLLECTION = "fictional_candidate_totals"

EXPECTED_CANDIDATES = (
    "Fictional Candidate A",
    "Fictional Candidate B",
    "Fictional Candidate C"
)


def build_totals_snapshot(counts):

    require_standalone_export_environment()

    if not isinstance(counts, dict):
        raise ValueError("INVALID_COUNTS")

    if set(counts) != set(EXPECTED_CANDIDATES):
        raise ValueError("INVALID_CANDIDATES")

    for value in counts.values():

        if type(value) is not int or value < 0:
            raise ValueError("INVALID_VOTE_COUNT")

    payload = {
        "candidate_a": counts["Fictional Candidate A"],
        "candidate_b": counts["Fictional Candidate B"],
        "candidate_c": counts["Fictional Candidate C"],
        "total_votes": sum(counts.values()),
        "fictional_only": True
    }

    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":")
    )

    snapshot_id = "TOTALS-" + hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest().upper()

    return {
        "collection": EXPECTED_COLLECTION,
        "document_id": snapshot_id,
        "payload": payload
    }


def build_totals_firestore_document(counts):

    snapshot = build_totals_snapshot(counts)

    payload = snapshot["payload"]

    fields = {}

    for name, value in payload.items():

        if type(value) is bool:
            fields[name] = {
                "booleanValue": value
            }

        elif type(value) is int:
            fields[name] = {
                "integerValue": str(value)
            }

        else:
            raise ValueError("INVALID_SNAPSHOT_FIELD")

    return {
        "collection": snapshot["collection"],
        "document_id": snapshot["document_id"],
        "document": {
            "fields": fields
        }
    }


def upload_totals_snapshot(counts):

    from app.services.synthetic_live_transport import (
        EXPECTED_BASE_URL
    )

    from app.services.digital_result_backup import (
        initialize_sync_client,
        classify_http_error
    )

    require_standalone_export_environment()

    snapshot = build_totals_firestore_document(counts)

    collection = snapshot["collection"]
    document_id = snapshot["document_id"]
    document = snapshot["document"]

    if collection != EXPECTED_COLLECTION:
        raise PermissionError("INVALID_TOTALS_COLLECTION")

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
            raise RuntimeError("SNAPSHOT_NAME_MISMATCH")

        if saved.get("fields") != document["fields"]:
            raise RuntimeError("SNAPSHOT_CONTENT_MISMATCH")

        return {
            "status": result,
            "document_id": document_id,
            "created_at": saved.get("createTime")
        }

    finally:

        client.close()
