import os


class Config:

    NON_SECRET_ACTIVATION_ENABLED = (
        os.getenv(
            "NON_SECRET_ACTIVATION_ENABLED", "false"
        ).lower() == "true"
    )

    NON_SECRET_DRAFT_CREATION_ENABLED = (
        os.getenv(
            "NON_SECRET_DRAFT_CREATION_ENABLED", "false"
        ).lower() == "true"
    )

    NON_SECRET_WORKER_ENABLED = (
        os.getenv(
            "NON_SECRET_WORKER_ENABLED", "false"
        ).lower() == "true"
    )

    NON_SECRET_SYNC_INTERVAL = 10



    # Explicit authorization for non-secret voting.
    NON_SECRET_VOTING_ENABLED = (
        os.getenv(
            "NON_SECRET_VOTING_ENABLED", "false"
        ).lower() == "true"
    )

    NON_SECRET_FIREBASE_SYNC_ENABLED = (
        os.getenv(
            "NON_SECRET_FIREBASE_SYNC_ENABLED", "false"
        ).lower() == "true"
    )

    NON_SECRET_AUTHORIZED_ELECTION_IDS = tuple(
        int(value.strip())
        for value in os.getenv(
            "NON_SECRET_AUTHORIZED_ELECTION_IDS", ""
        ).split(",")
        if value.strip()
    )



    # Main voting system cloud configuration.
    MAIN_FIREBASE_SYNC_ENABLED = os.getenv("MAIN_FIREBASE_SYNC_ENABLED", "false").lower() == "true"
    BALLOT_BACKUP_QUEUE_ENABLED = os.getenv("BALLOT_BACKUP_QUEUE_ENABLED", "false").lower() == "true"
    MAIN_FINAL_TOTALS_ENABLED = os.getenv("MAIN_FINAL_TOTALS_ENABLED", "false").lower() == "true"
    MAIN_AUTHORIZED_ELECTION_IDS = tuple(
        int(value.strip())
        for value in os.getenv(
            "MAIN_AUTHORIZED_ELECTION_IDS", ""
        ).split(",")
        if value.strip()
    )


    SECRET_KEY = os.environ.get("SECRET_KEY")

    if not SECRET_KEY:
     raise RuntimeError(
        "SECRET_KEY is missing. Configure it in the .env file."
    )

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "sqlite:///secure_voting.db"
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    WEBAUTHN_RP_ID = "localhost"

    WEBAUTHN_RP_NAME = "Secure Voting System"

    WEBAUTHN_ORIGIN = "http://localhost:5000"

    FACE_MATCH_THRESHOLD = float(
    os.environ.get(
        "FACE_MATCH_THRESHOLD",
        "0.40"
    )
)