from datetime import datetime, timedelta

from flask_login import current_user

from app.extensions import db

from app.services.sync_database_guard import (
    verify_sync_database_protection
)
from app.models import (
    User,
    Election,
    Candidate,
    DemoElection,
    Vote,
    VoterParticipation
)


def require_demo_admin():

    if not current_user.is_authenticated:
        raise PermissionError("AUTHENTICATION_REQUIRED")

    if current_user.role != "admin":
        raise PermissionError("ADMIN_REQUIRED")

    admin_id = current_user.id

    if type(admin_id) is not int or admin_id <= 0:
        raise PermissionError("INVALID_ADMIN_ID")

    try:

        administrator = db.session.get(
            User,
            admin_id,
            populate_existing=True
        )

    except Exception:

        raise PermissionError(
            "ADMIN_IDENTITY_VERIFICATION_FAILED"
        ) from None

    if (
        administrator is None
        or administrator.id != admin_id
        or administrator.role != "admin"
    ):

        raise PermissionError(
            "ADMIN_ROLE_REVALIDATION_FAILED"
        )

    return admin_id


def create_synthetic_election():

    admin_id = require_demo_admin()

    now = datetime.now()

    election = Election(
        title="SYNTHETIC DEMONSTRATION",
        description=(
            "Generated test data only. "
            "Not an actual voting election."
        ),
        start_date=now - timedelta(minutes=2),
        end_date=now - timedelta(minutes=1),
        status="closed"
    )

    try:
        verify_sync_database_protection()

        db.session.add(election)
        db.session.flush()

        demo = DemoElection(
            election_id=election.id,
            created_by=admin_id,
            export_authorized=False
        )

        db.session.add(demo)

        db.session.flush()

        for name in (
            "Synthetic Candidate A",
            "Synthetic Candidate B",
            "Synthetic Candidate C"
        ):
            db.session.add(
                Candidate(
                    name=name,
                    election_id=election.id
                )
            )

        election_id = election.id

        db.session.commit()

        return election_id

    except Exception:
        db.session.rollback()
        raise



def validate_demo_election(election_id):

    if type(election_id) is not int or election_id <= 0:
        raise ValueError("INVALID_ELECTION_ID")

    verify_sync_database_protection()

    demo = DemoElection.query.filter_by(
        election_id=election_id
    ).populate_existing().first()

    if demo is None:
        raise PermissionError("NOT_A_REGISTERED_DEMO")

    election = db.session.get(
        Election,
        election_id,
        populate_existing=True
    )

    if election is None:
        raise ValueError("ELECTION_NOT_FOUND")

    if (
        election.title != "SYNTHETIC DEMONSTRATION"
        or election.description != (
            "Generated test data only. "
            "Not an actual voting election."
        )
    ):
        raise PermissionError("INVALID_SYNTHETIC_ELECTION_MARKER")

    if election.status != "closed":
        raise PermissionError("ELECTION_NOT_CLOSED")

    if (
        not isinstance(election.start_date, datetime)
        or not isinstance(election.end_date, datetime)
        or election.start_date.tzinfo is not None
        or election.end_date.tzinfo is not None
    ):
        raise PermissionError("INVALID_ELECTION_TIMESTAMPS")

    if election.start_date >= election.end_date:
        raise PermissionError("INVALID_ELECTION_CHRONOLOGY")

    if election.end_date > datetime.now():
        raise PermissionError("ELECTION_NOT_ENDED")

    if Vote.query.filter_by(
        election_id=election_id
    ).count() > 0:
        raise PermissionError("ACTUAL_BALLOTS_PRESENT")

    if VoterParticipation.query.filter_by(
        election_id=election_id
    ).count() > 0:
        raise PermissionError("VOTER_PARTICIPATION_PRESENT")

    candidates = Candidate.query.filter_by(
        election_id=election_id
    ).populate_existing().all()

    expected_names = {
        "Synthetic Candidate A",
        "Synthetic Candidate B",
        "Synthetic Candidate C"
    }

    if (
        len(candidates) != 3
        or {candidate.name for candidate in candidates}
        != expected_names
    ):
        raise PermissionError("INVALID_SYNTHETIC_CANDIDATES")

    return demo


def authorize_demo_export(election_id):

    admin_id = require_demo_admin()

    try:
        demo = validate_demo_election(election_id)

        if demo.export_authorized:

            from app.services.demo_result_queue import (
                validate_export_authorizer
            )

            validate_export_authorizer(demo)

            return "ALREADY_AUTHORIZED"

        demo.export_authorized = True
        demo.authorized_by = admin_id
        demo.authorized_at = datetime.now()

        db.session.commit()

        return "AUTHORIZED"

    except Exception:
        db.session.rollback()
        raise



def is_registered_demo(election_id):

    return DemoElection.query.filter_by(
        election_id=election_id
    ).first() is not None
