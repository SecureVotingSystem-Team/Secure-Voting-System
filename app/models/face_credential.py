
from app.extensions import db


class FaceCredential(db.Model):
    __tablename__ = "face_credentials"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # Encrypted face embedding; do not store a plain embedding.
    encrypted_embedding = db.Column(
        db.LargeBinary,
        nullable=False
    )

    model_name = db.Column(
        db.String(100),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    updated_at = db.Column(
        db.DateTime,
        onupdate=db.func.now()
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "face_credential",
            uselist=False,
            cascade="all, delete-orphan"
        )
    )