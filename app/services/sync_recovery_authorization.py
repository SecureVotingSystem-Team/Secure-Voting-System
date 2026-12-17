"""Administrator identity guard for Firebase recovery review."""

from flask import has_request_context
from flask_login import current_user
from sqlalchemy.orm import Session

from app.extensions import db

from app.services.sync_recovery_readonly import (
    require_clean_recovery_session
)
from app.models import User

from app.agent.recovery_policy import evaluate_recovery_action
from app.agent.firebase_recovery import CATEGORY_ACTIONS




RECOVERY_REVIEW_ACTIONS = frozenset(
    CATEGORY_ACTIONS.values()
)


def require_recovery_administrator(action):
    """Verify identity and review eligibility without executing recovery."""

    if (
        type(action) is not str
        or action not in RECOVERY_REVIEW_ACTIONS
    ):
        raise PermissionError("RECOVERY_ACTION_NOT_ALLOWED")

    policy = evaluate_recovery_action(action)

    if (
        policy["permission"] != "administrator_approval"
        or policy["automatic_execution_allowed"]
        or not policy["administrator_approval_required"]
    ):
        raise PermissionError("RECOVERY_POLICY_REJECTED")

    if not has_request_context():
        raise PermissionError("RECOVERY_REQUEST_CONTEXT_REQUIRED")

    # Recovery authorization must not autoflush
    # pending application-session changes.
    try:
        require_clean_recovery_session()

        scoped_session = db.session()

        with scoped_session.no_autoflush:

            if not current_user.is_authenticated:
                raise PermissionError(
                    "AUTHENTICATION_REQUIRED"
                )

            if current_user.role != "admin":
                raise PermissionError("ADMIN_REQUIRED")

            admin_id = current_user.id

    except PermissionError:
        raise

    except Exception:
        raise PermissionError(
            "RECOVERY_IDENTITY_VERIFICATION_FAILED"
        ) from None

    if type(admin_id) is not int or admin_id <= 0:
        raise PermissionError("INVALID_ADMIN_ID")

    try:
        with scoped_session.no_autoflush:

            if (
                not current_user.is_authenticated
                or current_user.role != "admin"
                or type(current_user.id) is not int
                or current_user.id != admin_id
            ):
                raise PermissionError(
                    "RECOVERY_IDENTITY_MISMATCH"
                )

        # Use an independent session to avoid trusting an older
        # transaction or a cached ORM administrator object.
        with Session(bind=db.engine, autoflush=False) as session:
            administrator = session.get(User, admin_id)

            if (
                administrator is None
                or administrator.id != admin_id
                or administrator.role != "admin"
            ):
                raise PermissionError(
                    "ADMIN_ROLE_REVALIDATION_FAILED"
                )

    except PermissionError:
        raise

    except Exception:
        raise PermissionError(
            "RECOVERY_IDENTITY_VERIFICATION_FAILED"
        ) from None

    try:

        require_clean_recovery_session()

    except PermissionError:
        raise

    except Exception:
        raise PermissionError(
            "RECOVERY_IDENTITY_VERIFICATION_FAILED"
        ) from None

    return admin_id
