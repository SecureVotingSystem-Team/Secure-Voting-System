"""Verify immutable cloud final totals before deleting eligible academic local records."""
import hashlib
import json
from pathlib import Path

def verify_or_create_final(client, document_id, fields, create_verified_document):
    collection = "main_election_results"
    resource = f"{collection}/{document_id}"
    url = f"{client.base_url}/{resource}"
    expected_name = (
        f"projects/{client.project_id}/databases/{client.database_id}/documents/{resource}"
    )

    def read():
        response = client.session.get(url, timeout=client.timeout, allow_redirects=False)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RuntimeError(f"FIREBASE_HTTP_{response.status_code}")
        document = response.json()
        if document.get("name") != expected_name:
            raise RuntimeError("CLOUD_DOCUMENT_MISMATCH")
        if document.get("fields") != fields:
            raise RuntimeError("CLOUD_DATA_MISMATCH")
        return document

    # An already matching record is read-only; never overwrite mismatches.
    document = read()
    if document is None:
        # Existing create-only transport handles conflicts by matching the existing record.
        create_verified_document(client, collection, document_id, fields)
        document = read()
        if document is None:
            raise RuntimeError("FINAL_READBACK_MISSING")
    digest = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    return {
        "mode": "cloud_final_verified",
        "verified": True,
        "document_id": document_id,
        "project_id": client.project_id,
        "fields_sha256": digest,
        "total_votes": int(fields["total_votes"]["integerValue"])
    }

def ensure_final_synced_locked(database, election_id):
    # Caller MUST already hold election_activity and a SQLite reserved write lock.
    # Do not call the public (locking) sync wrapper here: that would reacquire the same lock.
    from app.extensions import db
    from app.models import Election
    from app.services.election_activity_lock import current_database
    from app.services.cloud_aggregate_reporting import _synchronize_aggregate_final_locked
    if current_database() != Path(database).resolve():
        raise PermissionError("Unexpected SQLite database.")
    db.session.rollback()
    try:
        election = db.session.get(Election, election_id, populate_existing=True)
        if election is None or election.status != "closed" or election.privacy_mode != "secret":
            raise PermissionError("Closed ordinary secret election required.")
        return _synchronize_aggregate_final_locked(election, require_readback=True)
    finally:
        db.session.rollback()
