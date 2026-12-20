import os
from pathlib import Path

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

from app.services.firebase_rest import (
    verify_credential_permissions
)


EXPECTED_PROJECT = "voting-main-d7d2c"

EXPECTED_ACCOUNT = (
    "main-voting-firestore-sync@"
    "voting-main-d7d2c.iam.gserviceaccount.com"
)

FIRESTORE_SCOPE = "https://www.googleapis.com/auth/datastore"


class MainFirebaseRESTClient:

    def __init__(self):

        if os.getenv(
            "MAIN_FIREBASE_SYNC_ENABLED", "false"
        ).lower() != "true":
            raise RuntimeError("MAIN_SYNC_DISABLED")

        if os.getenv(
            "VOTE_CLOUD_DEMO_ENABLED", "false"
        ).lower() != "false":
            raise RuntimeError("DEMO_ENVIRONMENT_BLOCKED")

        path = (
            Path(os.environ["LOCALAPPDATA"]).resolve()
            / "SecureVotingSystem"
            / "main_credentials"
            / "main-firestore-service-account.json"
        )

        if path.resolve(strict=True) != path:
            raise RuntimeError("REDIRECTED_CREDENTIAL_PATH")

        if not path.is_file():
            raise RuntimeError("CREDENTIAL_NOT_FOUND")

        verify_credential_permissions(path)

        self.credentials = (
            service_account.Credentials.from_service_account_file(
                str(path),
                scopes=[FIRESTORE_SCOPE]
            )
        )

        if self.credentials.project_id != EXPECTED_PROJECT:
            raise RuntimeError("PROJECT_MISMATCH")

        if self.credentials.service_account_email != EXPECTED_ACCOUNT:
            raise RuntimeError("ACCOUNT_MISMATCH")

        self.project_id = EXPECTED_PROJECT
        self.database_id = "(default)"

        self.base_url = (
            "https://firestore.googleapis.com/v1/projects/"
            f"{self.project_id}/databases/"
            f"{self.database_id}/documents"
        )

        self.session = AuthorizedSession(self.credentials)
        self.timeout = 15

    def close(self):
        self.session.close()



from app.services.election_activity_lock import guard_cloud_export

@guard_cloud_export
def synchronize_main_final_totals(election_id):

    from flask import current_app

    from app.services.main_election_authorization import (
        require_main_election_authorization
    )

    from app.services.evm_candidate_totals import (
        calculate_evm_candidate_totals
    )

    from app.services.main_totals_privacy import (
        validate_main_final_totals
    )

    if not current_app.config.get(
        "MAIN_FINAL_TOTALS_ENABLED", False
    ):
        raise PermissionError("FINAL_TOTALS_EXPORT_DISABLED")

    require_main_election_authorization(election_id)

    result = calculate_evm_candidate_totals(election_id)

    totals = {}

    for candidate in result["candidate_totals"]:

        name = candidate["candidate_name"]

        if name in totals:
            raise ValueError("DUPLICATE_CANDIDATE_NAME")

        totals[name] = candidate["total_votes"]

    validate_main_final_totals(
        totals,
        result["total_votes"]
    )

    fields = {
        "election_id": {
            "integerValue": str(election_id)
        },
        "total_votes": {
            "integerValue": str(result["total_votes"])
        },
        "candidate_totals": {
            "mapValue": {
                "fields": {
                    name: {"integerValue": str(count)}
                    for name, count in totals.items()
                }
            }
        },
        "election_status": {
            "stringValue": "closed"
        }
    }

    collection = "main_election_results"
    document_id = f"ELECTION-{election_id}-FINAL"

    client = MainFirebaseRESTClient()

    try:

        url = f"{client.base_url}/{collection}"

        response = client.session.post(
            url,
            params={"documentId": document_id},
            json={"fields": fields},
            timeout=client.timeout,
            allow_redirects=False
        )

        if response.status_code == 409:

            response = client.session.get(
                f"{url}/{document_id}",
                timeout=client.timeout,
                allow_redirects=False
            )

        if response.status_code != 200:
            raise RuntimeError(
                f"FIREBASE_HTTP_{response.status_code}"
            )

        document = response.json()

        expected_name = (
            f"projects/{client.project_id}/"
            f"databases/{client.database_id}/"
            f"documents/{collection}/{document_id}"
        )

        if document.get("name") != expected_name:
            raise RuntimeError("CLOUD_DOCUMENT_MISMATCH")

        if document.get("fields") != fields:
            raise RuntimeError("CLOUD_TOTALS_MISMATCH")

        return {
            "status": "synced",
            "election_id": election_id,
            "total_votes": result["total_votes"]
        }

    finally:
        client.close()


@guard_cloud_export
def synchronize_main_receipts(election_id):

    import re
    from flask import current_app
    from app.extensions import db
    from app.models import Vote, BallotBackupQueue

    from app.services.main_election_authorization import (
        require_main_election_authorization
    )

    if not current_app.config.get(
        "BALLOT_BACKUP_QUEUE_ENABLED", False
    ):
        raise PermissionError("RECEIPT_EXPORT_DISABLED")

    if election_id == 1:
        raise PermissionError("EXISTING_ELECTION_EXCLUDED")

    require_main_election_authorization(election_id)

    records = (
        db.session.query(BallotBackupQueue, Vote)
        .join(Vote, BallotBackupQueue.vote_id == Vote.id)
        .filter(
            Vote.election_id == election_id,
            BallotBackupQueue.status == "pending"
        )
        .all()
    )

    payloads = []

    for record, vote in records:

        serial = vote.serial_number

        if not isinstance(serial, str):
            raise ValueError("INVALID_RECEIPT")

        if not re.fullmatch(
            rf"VOTE-{election_id}-[A-F0-9]{{16}}",
            serial
        ):
            raise ValueError("INVALID_RECEIPT_FORMAT")

        payloads.append((record.id, serial))

    from secrets import SystemRandom
    from datetime import datetime, timezone

    total_votes = Vote.query.filter_by(
        election_id=election_id
    ).count()

    if total_votes < 10:
        raise PermissionError("INSUFFICIENT_BALLOTS")

    queue_records = (
        db.session.query(BallotBackupQueue)
        .join(Vote, BallotBackupQueue.vote_id == Vote.id)
        .filter(Vote.election_id == election_id)
        .all()
    )

    if len(queue_records) != total_votes:
        raise PermissionError("INCOMPLETE_RECEIPT_QUEUE")

    if any(
        record.status not in ("pending", "synced")
        for record in queue_records
    ):
        raise PermissionError("INVALID_QUEUE_STATUS")

    if not payloads:
        return {
            "status": "synced",
            "election_id": election_id,
            "uploaded": 0
        }

    SystemRandom().shuffle(payloads)

    collection = "main_evm_receipts"
    client = MainFirebaseRESTClient()
    uploaded = 0

    try:

        url = f"{client.base_url}/{collection}"

        for record_id, serial in payloads:

            fields = {
                "serial_number": {
                    "stringValue": serial
                },
                "election_id": {
                    "integerValue": str(election_id)
                }
            }

            response = client.session.post(
                url,
                params={"documentId": serial},
                json={"fields": fields},
                timeout=client.timeout,
                allow_redirects=False
            )

            if response.status_code == 409:

                response = client.session.get(
                    f"{url}/{serial}",
                    timeout=client.timeout,
                    allow_redirects=False
                )

            if response.status_code != 200:
                raise RuntimeError(
                    f"FIREBASE_HTTP_{response.status_code}"
                )

            document = response.json()

            expected_name = (
                f"projects/{client.project_id}/"
                f"databases/{client.database_id}/"
                f"documents/{collection}/{serial}"
            )

            if document.get("name") != expected_name:
                raise RuntimeError("CLOUD_DOCUMENT_MISMATCH")

            if document.get("fields") != fields:
                raise RuntimeError("CLOUD_RECEIPT_MISMATCH")

            record = db.session.get(
                BallotBackupQueue, record_id
            )

            if record is None:
                raise RuntimeError("QUEUE_RECORD_NOT_FOUND")

            record.status = "synced"
            record.synced_at = datetime.now(
                timezone.utc
            ).replace(tzinfo=None)

            record.last_error = None
            record.next_retry_at = None

            db.session.commit()

            uploaded += 1

        return {
            "status": "synced",
            "election_id": election_id,
            "uploaded": uploaded
        }

    except Exception:

        db.session.rollback()

        if "record_id" in locals():

            failed_record = db.session.get(
                BallotBackupQueue, record_id
            )

            if (
                failed_record is not None
                and failed_record.status == "pending"
            ):
                failed_record.retry_count += 1
                failed_record.last_error = "SYNC_ATTEMPT_FAILED"
                db.session.commit()

        raise

    finally:
        client.close()

