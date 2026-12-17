from app.extensions import db


class Candidate(db.Model):
    __tablename__ = "candidates"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(100),
        nullable=False
    )

    election_id = db.Column(
        db.Integer,
        db.ForeignKey("elections.id"),
        nullable=False
    )

    election = db.relationship(
        "Election",
        back_populates="candidates"
    )