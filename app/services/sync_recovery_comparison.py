"""Pure comparison of synthetic Firestore recovery evidence."""

from app.services.digital_result_backup import (
    validate_cloud_export_payload,
    build_collection_path
)

from app.services.firebase_rest import EXPECTED_PROJECT


def classify_remote_document(
    resolved,
    queue_id,
    status_code,
    document
):

    payload = validate_cloud_export_payload(
        resolved,
        queue_id
    )

    collection = build_collection_path(
        resolved["election_id"]
    )

    expected_name = (
        f"projects/{EXPECTED_PROJECT}/"
        f"databases/(default)/documents/"
        f"{collection}/{payload['serial_number']}"
    )

    expected_fields = {
        key: {"stringValue": value}
        for key, value in payload.items()
    }

    outcome = "REMOTE_OUTCOME_UNVERIFIED"

    if type(status_code) is int:

        if status_code == 200:

            if (
                type(document) is dict
                and document.get("name") == expected_name
                and type(document.get("fields")) is dict
            ):

                if document["fields"] == expected_fields:

                    outcome = "DOCUMENT_MATCH"

                else:

                    outcome = "DOCUMENT_CONFLICT"

        elif status_code == 404:

            if type(document) is dict:

                error = document.get("error")

                if (
                    type(error) is dict
                    and type(error.get("code")) is int
                    and error["code"] == 404
                    and error.get("status") == "NOT_FOUND"
                ):

                    outcome = "DOCUMENT_NOT_FOUND"

    return {
        "status": outcome,
        "matching_document": outcome == "DOCUMENT_MATCH",
        "absence_reported": outcome == "DOCUMENT_NOT_FOUND",
        "conflict_detected": outcome == "DOCUMENT_CONFLICT",
        "response_classified": (
            outcome != "REMOTE_OUTCOME_UNVERIFIED"
        ),
        "remote_outcome_verified": False,
        "marker_record_attribution_verified": False,
        "recovery_authorized": False,
        "resume_authorized": False,
        "read_only": True
    }
