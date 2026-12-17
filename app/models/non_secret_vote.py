from app.extensions import db


class NonSecretVote(db.Model):

    __tablename__ = "non_secret_votes"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    vote_id = db.Column(
        db.Integer,
        db.ForeignKey("votes.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    candidate_name = db.Column(
        db.String(100),
        nullable=False
    )

    serial_number = db.Column(
        db.String(100),
        nullable=False,
        unique=True
    )

    notice_version = db.Column(
        db.String(30),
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
            "status IN ('pending', 'synced', 'failed')",
            name="valid_non_secret_sync_status"
        ),
        db.CheckConstraint(
            "retry_count >= 0",
            name="valid_non_secret_retry_count"
        ),
        db.CheckConstraint(
            "length(trim(candidate_name)) > 0",
            name="valid_non_secret_candidate_name"
        ),
        db.CheckConstraint(
            "(status = 'synced' AND synced_at IS NOT NULL) "
            "OR (status != 'synced' AND synced_at IS NULL)",
            name="valid_non_secret_sync_timestamp"
        ),
    )
