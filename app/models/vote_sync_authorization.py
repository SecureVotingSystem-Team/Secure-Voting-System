from app.extensions import db


class VoteSyncAuthorization(db.Model):

    __tablename__ = "vote_sync_authorizations"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        nullable=False,
        unique=True
    )

    authorized_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    fictional_data_confirmed = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="0"
    )

    export_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="0"
    )

    authorized_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now()
    )

    __table_args__ = (
        db.CheckConstraint(
            "fictional_data_confirmed IN (0, 1)",
            name="valid_fictional_data_confirmation"
        ),

        db.CheckConstraint(
            "export_enabled IN (0, 1)",
            name="valid_vote_export_enabled"
        ),

        db.CheckConstraint(
            "export_enabled = 0 OR fictional_data_confirmed = 1",
            name="require_fictional_data_confirmation"
        ),
    )
