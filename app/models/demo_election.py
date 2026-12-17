from app.extensions import db


class DemoElection(db.Model):
    __tablename__ = "demo_elections"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        unique=True,
        nullable=False
    )

    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    authorized_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    export_authorized = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now()
    )

    authorized_at = db.Column(
        db.DateTime,
        nullable=True
    )

    __table_args__ = (
        db.CheckConstraint(
            "(export_authorized = 0 "
            "AND authorized_by IS NULL "
            "AND authorized_at IS NULL) OR "
            "(export_authorized = 1 "
            "AND authorized_by IS NOT NULL "
            "AND authorized_at IS NOT NULL)",
            name="valid_demo_export_authorization"
        ),
    )
