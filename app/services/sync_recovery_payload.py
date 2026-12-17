"""Protected independent recovery payload interface."""

from app.services.sync_recovery_readonly_payload import (
    resolve_readonly_recovery_payload
)


RECOVERY_PAYLOAD_ACTION = "investigate_firebase_persistence_failure"


def resolve_recovery_payload(queue_id):
    """Resolve synthetic evidence without authorizing transmission."""

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_QUEUE_ID")

    try:

        return resolve_readonly_recovery_payload(queue_id)

    except RuntimeError as error:

        if str(error) != "RECOVERY_READONLY_PAYLOAD_RESOLUTION_FAILED":
            raise

        raise RuntimeError(
            "RECOVERY_PAYLOAD_RESOLUTION_FAILED"
        ) from None
