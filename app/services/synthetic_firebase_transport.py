from app.services.vote_sync_demo_payload import (
    COLLECTION_NAME,
    validate_synthetic_payload
)


def build_firestore_document(payload):

    validated = validate_synthetic_payload(payload)

    return {
        "fields": {
            "serial_number": {
                "stringValue": validated["serial_number"]
            },
            "candidate_name": {
                "stringValue": validated["candidate_name"]
            }
        }
    }


def verify_firestore_document(document, expected_payload):

    expected = build_firestore_document(
        expected_payload
    )

    if type(document) is not dict:
        return False

    return document.get("fields") == expected["fields"]


def build_document_destination(payload):

    validated = validate_synthetic_payload(payload)

    return {
        "collection": COLLECTION_NAME,
        "document_id": validated["serial_number"]
    }
