from app.services.non_secret_candidate_totals import (
    calculate_non_secret_candidate_totals
)

from app.services.non_secret_cloud_authorization import (
    require_non_secret_cloud_authorization
)

from app.services.main_firebase_rest import (
    MainFirebaseRESTClient
)

from app.services.firestore_verified_transport import (
    create_verified_document
)


def prepare_non_secret_totals_document(election_id):

    result = calculate_non_secret_candidate_totals(
        election_id
    )

    candidate_values = []

    for candidate in result["candidate_totals"]:

        candidate_values.append({
            "mapValue": {
                "fields": {
                    "candidate_id": {
                        "integerValue": str(
                            candidate["candidate_id"]
                        )
                    },
                    "candidate_name": {
                        "stringValue": candidate["candidate_name"]
                    },
                    "total_votes": {
                        "integerValue": str(
                            candidate["total_votes"]
                        )
                    }
                }
            }
        })

    return {
        "collection": "main_non_secret_results",
        "document_id": f"ELECTION-{election_id}-FINAL",
        "fields": {
            "election_id": {
                "integerValue": str(election_id)
            },
            "election_status": {
                "stringValue": "closed"
            },
            "privacy_mode": {
                "stringValue": "non_secret"
            },
            "total_votes": {
                "integerValue": str(result["total_votes"])
            },
            "candidate_totals": {
                "arrayValue": {
                    "values": candidate_values
                }
            }
        }
    }




def require_individual_sync_completion(election_id):

    from app.extensions import db
    from app.models import NonSecretVote

    records = (
        db.session.query(NonSecretVote)
        .filter_by(election_id=election_id)
        .all()
    )

    if any(record.status == "failed" for record in records):
        raise PermissionError("INDIVIDUAL_SYNC_FAILED")

    if any(record.status != "synced" for record in records):
        raise PermissionError("INDIVIDUAL_SYNC_PENDING")

    return True


def synchronize_non_secret_final_totals(election_id):

    election = require_non_secret_cloud_authorization(
        election_id
    )

    if election.status != "closed":
        raise PermissionError("ELECTION_NOT_CLOSED")

    require_individual_sync_completion(election_id)

    document = prepare_non_secret_totals_document(
        election_id
    )

    client = MainFirebaseRESTClient()

    try:

        verified = create_verified_document(
            client,
            document["collection"],
            document["document_id"],
            document["fields"]
        )

        if verified is not True:
            raise RuntimeError("CLOUD_TOTALS_MISMATCH")

        return {
            "status": "synced",
            "election_id": election_id,
            "total_votes": int(
                document["fields"]["total_votes"]["integerValue"]
            )
        }

    finally:
        client.close()


def process_non_secret_final_totals(election_id):

    from app.services.main_firebase_retry import (
        classify_main_firebase_error
    )

    try:

        election = require_non_secret_cloud_authorization(
            election_id
        )

        if election.status != "closed":
            return {
                "status": "waiting",
                "error": None
            }

        result = synchronize_non_secret_final_totals(
            election_id
        )

        if result.get("status") != "synced":
            raise RuntimeError("CLOUD_TOTALS_MISMATCH")

        return {
            "status": "synced",
            "error": None
        }

    except Exception as error:

        if (
            isinstance(error, PermissionError)
            and str(error) == "INDIVIDUAL_SYNC_PENDING"
        ):
            return {
                "status": "waiting",
                "error": None
            }

        if (
            isinstance(error, PermissionError)
            and str(error) == "INDIVIDUAL_SYNC_FAILED"
        ):
            return {
                "status": "blocked",
                "error": "INDIVIDUAL_SYNC_FAILED"
            }

        action, code = classify_main_firebase_error(error)

        return {
            "status": action,
            "error": code
        }
