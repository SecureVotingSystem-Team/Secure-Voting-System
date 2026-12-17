from app.extensions import db


class SyntheticResultOutbox(db.Model):

    __tablename__ = "synthetic_result_outbox"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    serial_number = db.Column(
        db.String(42),
        nullable=False,
        unique=True
    )

    candidate_name = db.Column(
        db.String(100),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True
    )

    retry_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default="0"
    )

    next_retry_at = db.Column(
        db.DateTime,
        nullable=True
    )

    last_error = db.Column(
        db.String(80),
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now()
    )

    synced_at = db.Column(
        db.DateTime,
        nullable=True
    )

    __table_args__ = (

        db.CheckConstraint(
            "length(serial_number) = 42 "
            "AND substr(serial_number, 1, 10) = 'FICTIONAL-' "
            "AND substr(serial_number, 11) "
            "NOT GLOB '*[^A-F0-9]*'",
            name="valid_synthetic_serial"
        ),

        db.CheckConstraint(
            "candidate_name IN ("
            "'Fictional Candidate A', "
            "'Fictional Candidate B', "
            "'Fictional Candidate C')",
            name="valid_synthetic_candidate"
        ),

        db.CheckConstraint(
            "status IN ('pending', 'synced', 'failed')",
            name="valid_synthetic_status"
        ),

        db.CheckConstraint(
            "typeof(retry_count) = 'integer' "
            "AND retry_count BETWEEN 0 AND 2147483647",
            name="valid_synthetic_retry_count"
        ),

        db.CheckConstraint(
            "(status = 'pending' AND synced_at IS NULL) "
            "OR (status = 'synced' AND synced_at IS NOT NULL "
            "AND last_error IS NULL AND next_retry_at IS NULL) "
            "OR (status = 'failed' AND synced_at IS NULL "
            "AND last_error IS NOT NULL AND next_retry_at IS NULL)",
            name="valid_synthetic_state"
        ),

    )
