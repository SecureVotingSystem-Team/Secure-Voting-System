import os

from pathlib import Path
from dotenv import load_dotenv

load_dotenv(
    Path(__file__).resolve().parent / ".env",
    override=False
)

from run_synthetic_export import create_export_app
from app.extensions import db

from app.services.synthetic_export_guard import (
    LOCK_PATH,
    require_standalone_export_environment
)

from app.services.sync_worker_lock import SyncWorkerLock

from app.services.fictional_evm_sync_worker import (
    synchronize_pending_evm_receipts
)


def main():

    app = create_export_app()

    with SyncWorkerLock(LOCK_PATH):

        with app.app_context():

            try:

                require_standalone_export_environment()

                result = synchronize_pending_evm_receipts(
                    limit=1
                )

                print("EVM RECORDS PROCESSED:",
                      result["processed"])

                print("EVM RECORDS SYNCED:",
                      result["synced"])

                print("EVM RECORDS RETRIED:",
                      result["retried"])

                print("EVM RECORDS FAILED:",
                      result["failed"])

                print("EVM SYNC CYCLE COMPLETED")

            finally:

                db.session.rollback()
                db.session.remove()


if __name__ == "__main__":
    main()
