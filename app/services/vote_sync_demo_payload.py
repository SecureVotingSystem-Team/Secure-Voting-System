import re
import secrets

from app.services.vote_sync_service import (
    FICTIONAL_CANDIDATES
)

from app.services.vote_sync_payload import (
    validate_fictional_dataset
)


COLLECTION_NAME = "fictional_voting_results"

SERIAL_PATTERN = re.compile(
    r"FICTIONAL-[A-F0-9]{32}"
)


def validate_synthetic_payload(payload):

    if type(payload) is not dict:
        raise ValueError("INVALID_PAYLOAD_TYPE")

    if set(payload) != {
        "serial_number",
        "candidate_name"
    }:
        raise ValueError("INVALID_PAYLOAD_FIELDS")

    serial = payload["serial_number"]
    candidate = payload["candidate_name"]

    if type(serial) is not str:
        raise ValueError("INVALID_SERIAL_TYPE")

    if not SERIAL_PATTERN.fullmatch(serial):
        raise ValueError("INVALID_SYNTHETIC_SERIAL")

    if type(candidate) is not str:
        raise ValueError("INVALID_CANDIDATE_TYPE")

    if candidate not in FICTIONAL_CANDIDATES:
        raise PermissionError("NONFICTIONAL_CANDIDATE")

    return {
        "serial_number": serial,
        "candidate_name": candidate
    }


def generate_synthetic_payload(election_id):

    validate_fictional_dataset(election_id)

    payload = {
        "serial_number": (
            "FICTIONAL-"
            + secrets.token_hex(16).upper()
        ),
        "candidate_name": secrets.choice(
            sorted(FICTIONAL_CANDIDATES)
        )
    }

    return validate_synthetic_payload(payload)
