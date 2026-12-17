from collections import Counter

from run_synthetic_export import create_export_app

from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.synthetic_export_guard import (
    require_standalone_export_environment
)

from app.services.synthetic_live_transport import (
    EXPECTED_BASE_URL,
    EXPECTED_COLLECTION,
    verify_cloud_response
)

from app.services.synthetic_firebase_transport import (
    build_document_destination
)

from app.services.vote_sync_demo_payload import (
    validate_synthetic_payload
)

from app.services.digital_result_backup import (
    initialize_sync_client
)


def verify_totals():

    app = create_export_app()

    with app.app_context():

        require_standalone_export_environment()

        records = SyntheticResultOutbox.query.filter_by(
            status="synced"
        ).all()

        payloads = [
            validate_synthetic_payload({
                "serial_number": record.serial_number,
                "candidate_name": record.candidate_name
            })
            for record in records
        ]

        db.session.remove()

        counts = Counter({
            "Fictional Candidate A": 0,
            "Fictional Candidate B": 0,
            "Fictional Candidate C": 0
        })

        client = initialize_sync_client()

        try:

            if not client.sync_enabled:
                raise PermissionError("SYNC_DISABLED")

            if client.base_url != EXPECTED_BASE_URL:
                raise PermissionError("INVALID_DESTINATION")

            for payload in payloads:

                destination = build_document_destination(payload)

                if destination["collection"] != EXPECTED_COLLECTION:
                    raise PermissionError("INVALID_COLLECTION")

                document_id = destination["document_id"]

                response = client.session.get(
                    f"{EXPECTED_BASE_URL}/{EXPECTED_COLLECTION}/{document_id}",
                    timeout=client.timeout,
                    allow_redirects=False
                )

                if response.status_code != 200:
                    raise RuntimeError(
                        f"VERIFICATION_FAILED_HTTP_{response.status_code}"
                    )

                document_name = (
                    "projects/voting-system-ed7f5/"
                    "databases/(default)/documents/"
                    f"{EXPECTED_COLLECTION}/{document_id}"
                )

                verify_cloud_response(
                    response,
                    payload,
                    document_name
                )

                counts[payload["candidate_name"]] += 1

                print("VERIFIED:", document_id)

        finally:

            client.close()
            db.session.remove()

        from app.services.fictional_totals_snapshot import (
            upload_totals_snapshot
        )

        snapshot = upload_totals_snapshot(dict(counts))

        print("TOTALS SNAPSHOT:", snapshot["status"])
        print("SNAPSHOT DOCUMENT:", snapshot["document_id"])
        print("SNAPSHOT CREATED AT:", snapshot["created_at"])

        print("\nCLOUD-VERIFIED CANDIDATE TOTALS")
        print("-" * 45)

        for candidate, total in counts.items():
            print(f"{candidate}: {total}")

        print("Total verified:", sum(counts.values()))


if __name__ == "__main__":

    from app.services.synthetic_export_guard import LOCK_PATH

    from app.services.sync_worker_lock import SyncWorkerLock

    from app.services.synthetic_export_authorization import (
        require_synthetic_export_authorization
    )

    require_synthetic_export_authorization()

    with SyncWorkerLock(LOCK_PATH):
        verify_totals()
