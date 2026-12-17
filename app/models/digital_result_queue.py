from app.extensions import db


class DigitalResultQueue(db.Model):
    __tablename__ = "digital_result_queue"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    serial_number = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        nullable=False,
        index=True
    )

    encrypted_candidate = db.Column(
        db.LargeBinary,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        index=True
    )

    retry_count = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    next_retry_at = db.Column(
        db.DateTime,
        nullable=True
    )

    last_error = db.Column(
        db.String(250),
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
            "status IN ('pending', 'synced', 'failed')",
            name="valid_digital_result_status"
        ),
        db.CheckConstraint(
            "retry_count >= 0",
            name="valid_digital_result_retry_count"
        ),
        db.CheckConstraint(
            "substr(serial_number, 1, 5) = 'DEMO_'",
            name="digital_result_demo_serial"
        ),
    )
