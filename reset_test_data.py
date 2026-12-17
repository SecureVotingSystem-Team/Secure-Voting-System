from app import create_app
from app.extensions import db
from app.models import (
    User,
    WebAuthnCredential,
    Vote,
    VoterParticipation
)


app = create_app()


with app.app_context():

    print()
    print("======================================")
    print("   SECURE VOTING TEST DATA RESET")
    print("======================================")
    print()

    # Count existing records
    voter_count = User.query.filter_by(role="voter").count()
    credential_count = WebAuthnCredential.query.count()
    participation_count = VoterParticipation.query.count()
    vote_count = Vote.query.count()

    print("Current data:")
    print("Voters:", voter_count)
    print("Passkeys:", credential_count)
    print("Participation records:", participation_count)
    print("Votes:", vote_count)
    print()

    confirmation = input(
        "Type RESET to continue: "
    )

    if confirmation != "RESET":

        print()
        print("Reset cancelled.")
        print()

        raise SystemExit


    try:

        # --------------------------------------------------
        # 1. Delete anonymous votes
        # --------------------------------------------------

        Vote.query.delete(
            synchronize_session=False
        )


        # --------------------------------------------------
        # 2. Delete voter participation records
        # --------------------------------------------------

        VoterParticipation.query.delete(
            synchronize_session=False
        )


        # --------------------------------------------------
        # 3. Delete all WebAuthn credentials
        # --------------------------------------------------

        WebAuthnCredential.query.delete(
            synchronize_session=False
        )


        # --------------------------------------------------
        # 4. Delete ONLY voter accounts
        # --------------------------------------------------
        #
        # Admin accounts are NOT deleted.
        #

        User.query.filter_by(
            role="voter"
        ).delete(
            synchronize_session=False
        )


        # --------------------------------------------------
        # 5. Commit everything
        # --------------------------------------------------

        db.session.commit()


        print()
        print("======================================")
        print("       RESET COMPLETED SUCCESSFULLY")
        print("======================================")
        print()
        print("Deleted:")
        print("- All voter accounts")
        print("- All biometric/passkey credentials")
        print("- All voter participation records")
        print("- All votes")
        print()
        print("Kept:")
        print("- Admin accounts")
        print("- Elections")
        print("- Candidates")
        print("- Flask application code")
        print("- Database structure")
        print()
        print("You can now register voters again.")
        print()


    except Exception as error:

        db.session.rollback()

        print()
        print("======================================")
        print("             RESET FAILED")
        print("======================================")
        print()
        print("Error:")
        print(error)
        print()
        print("No changes were committed.")
        print()