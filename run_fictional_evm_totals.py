from pathlib import Path
from dotenv import load_dotenv

load_dotenv(
    Path(__file__).resolve().parent / ".env",
    override=False
)

from run_synthetic_export import create_export_app
from app.extensions import db
from app.models import Election

from app.services.synthetic_export_guard import (
    LOCK_PATH,
    require_standalone_export_environment
)

from app.services.sync_worker_lock import SyncWorkerLock

from app.services.fictional_evm_totals import (
    upload_evm_totals
)


def main():

    app = create_export_app()

    with SyncWorkerLock(LOCK_PATH):

        with app.app_context():

            try:

                require_standalone_export_environment()

                election = Election.query.filter_by(
                    title="FICTIONAL CLOUD VOTING DEMO"
                ).one_or_none()

                if election is None:
                    raise RuntimeError("ELECTION_NOT_FOUND")

                if election.status != "closed":

                    print("ELECTION STATUS:", election.status)
                    print("FINAL TOTALS: WAITING FOR CLOSURE")
                    print("EVM TOTALS CYCLE COMPLETED")
                    return

                try:

                    result = upload_evm_totals(election.id)

                    print("FINAL TOTALS:", result["status"])
                    print("DOCUMENT:", result["document_id"])

                except PermissionError as error:

                    if str(error) not in {
                        "INSUFFICIENT_BALLOTS_FOR_EXPORT",
                        "SMALL_RESULT_GROUP",
                        "INSUFFICIENT_RESULT_DIVERSITY"
                    }:
                        raise

                    print("FINAL TOTALS: WITHHELD")
                    print("REASON:", str(error))

                print("EVM TOTALS CYCLE COMPLETED")

            finally:

                db.session.rollback()
                db.session.remove()


if __name__ == "__main__":
    main()
