from app.extensions import db


class WebAuthnCredential(db.Model):
    __tablename__ = "webauthn_credentials"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    credential_id = db.Column(
        db.LargeBinary,
        unique=True,
        nullable=False
    )

    public_key = db.Column(
        db.LargeBinary,
        nullable=False
    )

    sign_count = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "webauthn_credentials",
            lazy=True
        )
    )