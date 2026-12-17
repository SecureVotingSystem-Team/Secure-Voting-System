from datetime import datetime

from app.extensions import db

from app.services.sync_database_guard import (
    verify_sync_database_protection
)

from app.models import (
    User,
    Candidate,
    DigitalResultQueue
)

from app.security.encryption import (
    encrypt_vote_choice
)

from app.services.demo_election_service import (
    require_demo_admin,
    validate_demo_election
)

from app.services.digital_result_backup import (
    generate_demo_serial,
    SERIAL_PATTERN
)


def validate_export_authorizer(demo):

    if (
        demo.export_authorized is not True
        or demo.authorized_by is None
        or demo.authorized_at is None
    ):

        raise PermissionError(
            "DEMO_EXPORT_NOT_AUTHORIZED"
        )

    authorizer_id = demo.authorized_by

    if type(authorizer_id) is not int or authorizer_id <= 0:

        raise PermissionError(
            "INVALID_DEMO_AUTHORIZER_ID"
        )

    if (
        not isinstance(demo.authorized_at, datetime)
        or demo.authorized_at.tzinfo is not None
        or demo.authorized_at > datetime.now()
    ):

        raise PermissionError(
            "INVALID_DEMO_AUTHORIZATION_TIME"
        )

    election_id = demo.election_id

    if type(election_id) is not int or election_id <= 0:

        raise PermissionError(
            "INVALID_ELECTION_ID"
        )

    from app.models import Election

    election = db.session.get(
        Election,
        election_id,
        populate_existing=True
    )

    if (
        election is None
        or not isinstance(election.end_date, datetime)
        or election.end_date.tzinfo is not None
        or demo.authorized_at < election.end_date
    ):

        raise PermissionError(
            "INVALID_DEMO_AUTHORIZATION_TIME"
        )

    try:

        authorizer = db.session.get(
            User,
            authorizer_id,
            populate_existing=True
        )

    except Exception:

        raise PermissionError(
            "DEMO_AUTHORIZER_VERIFICATION_FAILED"
        ) from None

    if (
        authorizer is None
        or authorizer.id != authorizer_id
        or authorizer.role != "admin"
    ):

        raise PermissionError(
            "DEMO_AUTHORIZER_ROLE_INVALID"
        )

    return authorizer_id


def generate_synthetic_result_queue(election_id):

    require_demo_admin()

    try:

        verify_sync_database_protection()

        demo = validate_demo_election(election_id)

        validate_export_authorizer(demo)

        existing = DigitalResultQueue.query.filter_by(
            election_id=election_id
        ).count()

        if existing:
            raise PermissionError(
                "DEMO_QUEUE_ALREADY_EXISTS"
            )

        candidates = Candidate.query.filter_by(
            election_id=election_id
        ).populate_existing().order_by(Candidate.id).all()

        generated_serials = set()

        for candidate in candidates:

            serial_number = generate_demo_serial()

            if not SERIAL_PATTERN.fullmatch(serial_number):
                raise ValueError(
                    "INVALID_DEMO_SERIAL"
                )

            if serial_number in generated_serials:
                raise ValueError(
                    "DUPLICATE_DEMO_SERIAL"
                )

            generated_serials.add(serial_number)

            encrypted_candidate = encrypt_vote_choice(
                candidate.id
            )

            if (
                not isinstance(encrypted_candidate, bytes)
                or not encrypted_candidate
            ):
                raise ValueError(
                    "CANDIDATE_ENCRYPTION_FAILED"
                )

            record = DigitalResultQueue(
                serial_number=serial_number,
                election_id=election_id,
                encrypted_candidate=encrypted_candidate,
                status="pending",
                retry_count=0,
                next_retry_at=None,
                last_error=None,
                synced_at=None
            )

            db.session.add(record)

        db.session.flush()

        if len(generated_serials) != 3:
            raise RuntimeError(
                "INVALID_SYNTHETIC_RESULT_COUNT"
            )

        db.session.commit()

        return {
            "status": "QUEUED",
            "election_id": election_id,
            "queued_count": len(generated_serials)
        }

    except Exception:

        db.session.rollback()
        raise


def resolve_demo_queue_payload(queue_id):

    from app.security.encryption import (
        decrypt_vote_choice
    )

    from app.services.digital_result_backup import (
        validate_demo_result
    )

    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("INVALID_QUEUE_ID")

    verify_sync_database_protection()

    record = db.session.get(
        DigitalResultQueue,
        queue_id,
        populate_existing=True
    )

    if record is None:
        raise ValueError("QUEUE_RECORD_NOT_FOUND")

    if record.status != "pending":
        raise PermissionError("QUEUE_NOT_PENDING")

    demo = validate_demo_election(
        record.election_id
    )

    validate_export_authorizer(demo)

    candidates = Candidate.query.filter_by(
        election_id=record.election_id
    ).populate_existing().all()

    candidate_map = {
        candidate.id: candidate.name
        for candidate in candidates
    }

    records = DigitalResultQueue.query.filter_by(
        election_id=record.election_id
    ).populate_existing().all()

    if len(records) != 3:
        raise PermissionError(
            "INVALID_DEMO_QUEUE_BATCH"
        )

    resolved_ids = {}

    for item in records:

        try:

            candidate_id = decrypt_vote_choice(
                item.encrypted_candidate
            )

        except Exception:

            raise ValueError(
                "INVALID_ENCRYPTED_CANDIDATE"
            ) from None

        if (
            type(candidate_id) is not int
            or candidate_id not in candidate_map
        ):
            raise PermissionError(
                "INVALID_QUEUE_CANDIDATE"
            )

        validate_demo_result(
            item.serial_number,
            candidate_map[candidate_id],
            item.election_id
        )

        resolved_ids[item.id] = candidate_id

    if set(resolved_ids.values()) != set(candidate_map):

        raise PermissionError(
            "INVALID_SYNTHETIC_RESULT_DISTRIBUTION"
        )

    candidate_name = candidate_map[
        resolved_ids[record.id]
    ]

    payload = validate_demo_result(
        record.serial_number,
        candidate_name,
        record.election_id
    )

    return {
        "queue_id": record.id,
        "election_id": record.election_id,
        "payload": payload
    }
