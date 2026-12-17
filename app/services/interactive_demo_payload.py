import secrets

from app.services.vote_sync_demo_payload import (
    validate_synthetic_payload
)

from app.services.vote_sync_service import (
    FICTIONAL_CANDIDATES
)


def generate_interactive_demo_payload(candidate_name):

    if type(candidate_name) is not str:
        raise ValueError("INVALID_CANDIDATE_TYPE")

    if candidate_name not in FICTIONAL_CANDIDATES:
        raise PermissionError("NONFICTIONAL_CANDIDATE")

    payload = {
        "serial_number": (
            "FICTIONAL-"
            + secrets.token_hex(16).upper()
        ),
        "candidate_name": candidate_name
    }

    return validate_synthetic_payload(payload)
