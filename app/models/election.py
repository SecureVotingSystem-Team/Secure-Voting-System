from app.extensions import db


class Election(db.Model):
    __tablename__ = "elections"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    title = db.Column(
        db.String(200),
        nullable=False
    )

    description = db.Column(
        db.Text,
        nullable=True
    )

    start_date = db.Column(
        db.DateTime,
        nullable=False
    )

    end_date = db.Column(
        db.DateTime,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="draft"
    )


    is_archived = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="0"
    )

    privacy_mode = db.Column(
        db.String(20),
        nullable=False,
        default="secret",
        server_default="secret"
    )

    __table_args__ = (
        db.CheckConstraint(
            "privacy_mode IN ('secret', 'non_secret')",
            name="valid_election_privacy_mode"
        ),
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    candidates = db.relationship(
        "Candidate",
        back_populates="election",
        cascade="all, delete-orphan"
    )