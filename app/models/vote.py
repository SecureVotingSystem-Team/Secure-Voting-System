from app.extensions import db


class VoterParticipation(db.Model):
    __tablename__ = "voter_participation"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        nullable=False
    )

    voted_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "election_id",
            name="unique_voter_election"
        ),
    )


class Vote(db.Model):
    __tablename__ = "votes"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        nullable=False
    )

    encrypted_candidate = db.Column(
        db.LargeBinary,
        nullable=False
    )

    serial_number = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    anonymous_token = db.Column(
        db.String(128),
        unique=True,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    election = db.relationship(
        "Election",
        backref=db.backref(
            "votes",
            lazy=True
        )
    )