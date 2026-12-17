from app.extensions import db


class BallotBackupQueue(db.Model):

    __tablename__ = "ballot_backup_queue"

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
            name="valid_ballot_backup_status"
        ),
        db.CheckConstraint(
            "retry_count >= 0",
            name="valid_ballot_backup_retry_count"
        ),
        db.CheckConstraint(
            "(status = 'synced' AND synced_at IS NOT NULL) OR "
            "(status != 'synced' AND synced_at IS NULL)",
            name="valid_ballot_backup_sync_time"
        ),
    )
