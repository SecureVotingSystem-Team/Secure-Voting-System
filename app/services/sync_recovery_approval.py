"""Request-bound, single-use synthetic recovery approval."""

from dataclasses import dataclass

from flask import g, request, has_request_context
from flask_login import login_fresh
from flask_wtf.csrf import validate_csrf

from app.services.sync_worker_lock import (
    require_recovery_execution_owner
)


RECOVERY_ACTION = "investigate_firebase_persistence_failure"

CONFIRMATION = "APPROVE_READ_ONLY_SYNTHETIC_INSPECTION"


@dataclass(frozen=True)
class RecoveryApproval:

    administrator_id: int
    queue_id: int
    action: str
    owner: object
    request_object: object


def require_approval_request():

    if not has_request_context():
        raise PermissionError(
            "RECOVERY_REQUEST_CONTEXT_REQUIRED"
        )

    if request.method != "POST":
        raise PermissionError(
            "RECOVERY_POST_REQUIRED"
        )

    if login_fresh() is not True:
        raise PermissionError(
            "RECOVERY_FRESH_LOGIN_REQUIRED"
        )

    try:

        validate_csrf(
            request.headers.get("X-CSRFToken")
        )

    except Exception:

        raise PermissionError(
            "RECOVERY_CSRF_REJECTED"
        ) from None

    return True


def issue_recovery_approval(queue_id):

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_QUEUE_ID")

    require_approval_request()

    if hasattr(g, "_synthetic_recovery_approval"):
        raise PermissionError(
            "RECOVERY_APPROVAL_ALREADY_ISSUED"
        )

    owner = require_recovery_execution_owner(
        RECOVERY_ACTION
    )

    body = request.get_json(silent=True)

    if (
        type(body) is not dict
        or set(body) != {
            "action", "queue_id", "confirmation"
        }
        or body["action"] != RECOVERY_ACTION
        or type(body["queue_id"]) is not int
        or body["queue_id"] != queue_id
        or body["confirmation"] != CONFIRMATION
    ):

        raise PermissionError(
            "RECOVERY_EXPLICIT_APPROVAL_REQUIRED"
        )

    approval = RecoveryApproval(
        administrator_id=owner.administrator_id,
        queue_id=queue_id,
        action=RECOVERY_ACTION,
        owner=owner,
        request_object=request._get_current_object()
    )

    g._synthetic_recovery_approval = approval
    g._synthetic_recovery_approval_used = False

    return approval


def consume_recovery_approval(approval, queue_id):

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_QUEUE_ID")

    require_approval_request()

    if (
        type(approval) is not RecoveryApproval
        or getattr(
            g, "_synthetic_recovery_approval", None
        ) is not approval
    ):

        raise PermissionError(
            "RECOVERY_APPROVAL_INVALID"
        )

    if getattr(
        g, "_synthetic_recovery_approval_used", True
    ) is not False:

        raise PermissionError(
            "RECOVERY_APPROVAL_ALREADY_USED"
        )

    if (
        approval.queue_id != queue_id
        or approval.action != RECOVERY_ACTION
        or approval.request_object
        is not request._get_current_object()
    ):

        raise PermissionError(
            "RECOVERY_APPROVAL_SCOPE_MISMATCH"
        )

    owner = require_recovery_execution_owner(
        RECOVERY_ACTION
    )

    if (
        owner is not approval.owner
        or owner.administrator_id
        != approval.administrator_id
    ):

        raise PermissionError(
            "RECOVERY_APPROVAL_OWNERSHIP_CHANGED"
        )

    g._synthetic_recovery_approval_used = True

    return True
