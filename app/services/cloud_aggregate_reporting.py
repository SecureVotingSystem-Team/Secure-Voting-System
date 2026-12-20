"""Authorized aggregate reporting only; no voter identities or ballot serials."""
import hashlib
import json
import logging
import os
from flask import current_app
from app.extensions import db
from app.models import Election, User, VoterParticipation, Vote
from app.services.main_backup_security import require_main_backup_environment
from app.services.main_firebase_rest import MainFirebaseRESTClient
from app.services.firestore_verified_transport import create_verified_document

log = logging.getLogger(__name__)


from threading import Lock
from time import monotonic
from datetime import datetime, timezone

_overview_lock = Lock()
_overview_records = {}
_overview_running = False
_overview_last_success = None
_overview_heartbeat = None
_overview_cloud_verified = None


def reporting_heartbeat(cloud_verified=False):
    global _overview_heartbeat
    global _overview_cloud_verified

    with _overview_lock:
        _overview_heartbeat = monotonic()

        if cloud_verified:
            _overview_cloud_verified = monotonic()



def record_final_status(election_id, status):
    global _overview_last_success

    with _overview_lock:
        _overview_records[election_id] = status

        if status == "synced":
            _overview_last_success = datetime.now(
                timezone.utc
            ).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")



def classify_overview_error(exc):

    code = str(exc)

    if isinstance(exc, PermissionError):

        if code in (
            "INSUFFICIENT_BALLOTS_FOR_EXPORT",
            "INSUFFICIENT_BALLOTS",
            "INSUFFICIENT_RESULT_DIVERSITY",
            "SMALL_CANDIDATE_GROUP"
        ):
            return "privacy_restricted"

        return "blocked"

    if isinstance(exc, ValueError):

        if code in (
            "NO_CANDIDATES_FOUND",
            "INSUFFICIENT_CANDIDATES",
            "Duplicate candidate name",
            "INVALID_CANDIDATE_NAME"
        ):
            return "invalid"

    if isinstance(exc, RuntimeError):

        if code == "CLOUD_DATA_MISMATCH":
            return "conflict"

    return "error"


def aggregate_overview():
    enabled = (
        os.getenv(
            "CLOUD_AGGREGATE_REPORTING_ENABLED", "false"
        ).lower() == "true"
        and current_app.config.get(
            "MAIN_FIREBASE_SYNC_ENABLED", False
        )
        and current_app.config.get(
            "MAIN_FINAL_TOTALS_ENABLED", False
        )
    )

    query = Election.query.filter_by(status="closed")

    if not auto_authorize():
        query = query.filter(
            Election.id.in_(
                current_app.config.get(
                    "MAIN_AUTHORIZED_ELECTION_IDS", ()
                )
            )
        )

    from app.services.local_test_election_cleanup import is_local_test
    closed_ids = {e.id for e in query.all() if not is_local_test(e.id)}

    with _overview_lock:
        records = dict(_overview_records)
        running = _overview_running
        last_success = _overview_last_success
        heartbeat = _overview_heartbeat
        cloud_verified = _overview_cloud_verified

    now = monotonic()

    heartbeat_age = (
        round(max(0, now - heartbeat), 1)
        if heartbeat is not None else None
    )

    cloud_age = (
        round(max(0, now - cloud_verified), 1)
        if cloud_verified is not None else None
    )

    if not enabled:
        worker_health = "Export disabled"
    elif not running:
        worker_health = "Stopped"
    elif heartbeat_age is None:
        worker_health = "Starting"
    elif heartbeat_age > 120:
        worker_health = "Progress delayed"
    else:
        worker_health = "Recent progress"

    if cloud_age is None:
        cloud_evidence = "Not yet verified"
    elif cloud_age <= 120:
        cloud_evidence = "Recently verified"
    else:
        cloud_evidence = "Previous verification only"


    synced = sum(
        records.get(i) == "synced" for i in closed_ids
    )

    blocked = sum(
        records.get(i) == "blocked" for i in closed_ids
    )

    errors = sum(
        records.get(i) == "error" for i in closed_ids
    )

    privacy_restricted = sum(
        records.get(i) == "privacy_restricted"
        for i in closed_ids
    )

    conflicts = sum(
        records.get(i) == "conflict"
        for i in closed_ids
    )

    invalid = sum(
        records.get(i) == "invalid"
        for i in closed_ids
    )

    pending = (
        len(closed_ids)
        - synced
        - blocked
        - errors
        - privacy_restricted
        - conflicts
        - invalid
    )

    return {
        "total_votes": Vote.query.count(),
        "synced": synced,
        "pending": pending,
        "blocked": blocked,
        "errors": errors,
        "privacy_restricted": privacy_restricted,
        "conflicts": conflicts,
        "invalid": invalid,
        "enabled": enabled,
        "worker_running": running,
        "worker_health": worker_health,
        "heartbeat_age": heartbeat_age,
        "cloud_evidence": cloud_evidence,
        "cloud_age": cloud_age,
        "last_success": last_success
    }



def auto_authorize():
    return os.getenv('CLOUD_AGGREGATE_AUTO_AUTHORIZE', 'false').lower() == 'true'


def authorized(election):
    from app.services.local_test_election_cleanup import is_local_test
    if is_local_test(election.id):
        raise PermissionError("LOCAL_TEST_EXPORT_BLOCKED")
    require_main_backup_environment()
    if os.getenv('CLOUD_AGGREGATE_REPORTING_ENABLED', 'false').lower() != 'true':
        raise PermissionError('Aggregate reporting disabled')
    if not auto_authorize() and election.id not in current_app.config.get('MAIN_AUTHORIZED_ELECTION_IDS', ()):
        raise PermissionError('Election not authorized')
    if election.privacy_mode not in ('secret', 'non_secret'):
        raise PermissionError('Unknown privacy mode')

def snapshot(election):
    registered = User.query.filter_by(role='voter').count()
    completed = VoterParticipation.query.join(User, User.id == VoterParticipation.user_id).filter(VoterParticipation.election_id == election.id, User.role == 'voter').count()
    votes = Vote.query.filter_by(election_id=election.id).count()
    if completed != votes or completed > registered:
        raise ValueError('Participation mismatch')
    data = dict(election_id=election.id, election_title=election.title, election_status=election.status,
                start_date=election.start_date.isoformat(), end_date=election.end_date.isoformat(),
                registered_current_roster=registered, completed=completed,
                turnout_percent=round(100*completed/registered, 1) if registered else 0.0)
    fields = {k: ({'integerValue': str(v)} if type(v) is int else {'doubleValue': v} if type(v) is float else {'stringValue': v}) for k,v in data.items()}
    digest = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    return f'ELECTION-{election.id}-{digest}', fields

def read_snapshot(client, doc_id, fields):
    path = f'election_turnout/{doc_id}'
    response = client.session.get(f'{client.base_url}/{path}', timeout=client.timeout, allow_redirects=False)
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise RuntimeError(f'HTTP {response.status_code}')
    doc = response.json()
    if doc.get('name') != f'projects/{client.project_id}/databases/{client.database_id}/documents/{path}' or doc.get('fields') != fields:
        raise ValueError('Cloud snapshot mismatch')
    return doc.get('createTime') or 'Verified (timestamp unavailable)'

def dashboard_status(election):
    try:
        authorized(election)
        doc_id, fields = snapshot(election)
        client = MainFirebaseRESTClient()
        try:
            stamp = read_snapshot(client, doc_id, fields)
            return {'percent': 100 if stamp else 0, 'message': 'Current aggregate snapshot verified' if stamp else 'Current snapshot not uploaded', 'timestamp': stamp}
        finally:
            client.close()
    except PermissionError:
        return {'percent': None, 'message': 'Reporting disabled or unauthorized', 'timestamp': None}
    except Exception:
        return {'percent': None, 'message': 'Cloud verification unavailable', 'timestamp': None}

def synchronize_aggregate_final(election):
    from app.services.election_activity_lock import election_activity, current_database
    election_id = election.id
    with election_activity(current_database(), election_id):
        db.session.rollback()
        fresh = db.session.get(Election, election_id, populate_existing=True)
        if fresh is None:
            raise PermissionError("ELECTION_NOT_FOUND")
        return _synchronize_aggregate_final_locked(fresh)


def _synchronize_aggregate_final_locked(election, *, require_readback=False):
    from app.services.evm_candidate_totals import calculate_evm_candidate_totals
    from app.services.main_totals_privacy import validate_main_final_totals, validate_disclosed_final_totals
    authorized(election)
    if election.status != 'closed' or not current_app.config.get('MAIN_FINAL_TOTALS_ENABLED', False):
        raise PermissionError('Final totals not permitted')
    disclosed = (election.description or '').endswith('Final aggregate disclosure policy: After election closure, exact candidate-wise vote totals may be stored in Firebase regardless of turnout. Individual ballots remain confidential.')
    result = calculate_evm_candidate_totals(
        election.id, for_export=not disclosed
    )
    totals = {}
    for row in result['candidate_totals']:
        name = row['candidate_name']
        if name in totals:
            raise ValueError('Duplicate candidate name')
        totals[name] = row['total_votes']
    if disclosed:
        validate_disclosed_final_totals(totals, result['total_votes'])
    else:
        validate_main_final_totals(totals, result['total_votes'])
    fields = {
        'election_id': {'integerValue': str(election.id)},
        'election_status': {'stringValue': 'closed'},
        'total_votes': {'integerValue': str(result['total_votes'])},
        'candidate_totals': {'mapValue': {'fields': {name: {'integerValue': str(count)} for name, count in totals.items()}}}
    }
    client = MainFirebaseRESTClient()
    try:
        document_id = f'ELECTION-{election.id}-FINAL'
        if require_readback:
            from app.services.pre_cleanup_final_sync import verify_or_create_final
            return verify_or_create_final(client, document_id, fields, create_verified_document)
        create_verified_document(client, 'main_election_results', document_id, fields)
    finally:
        client.close()


def _run_reporting(app, stop_event):
    while not stop_event.is_set():
        reporting_heartbeat()
        if os.getenv('CLOUD_AGGREGATE_REPORTING_ENABLED', 'false').lower() != 'true':
            return
        with app.app_context():
            election_ids = [row[0] for row in db.session.query(Election.id).all()] if auto_authorize() else app.config.get('MAIN_AUTHORIZED_ELECTION_IDS', ())
            from app.services.local_test_election_cleanup import is_local_test
            election_ids = [eid for eid in election_ids if not is_local_test(eid)]
            db.session.rollback()
            for election_id in election_ids:
                if stop_event.is_set():
                    break
                closed = False
                final_attempt = False
                try:
                    reporting_heartbeat()
                    from app.services.election_activity_lock import election_activity, current_database
                    with election_activity(current_database(), election_id):
                        db.session.rollback()
                        election = db.session.get(Election, election_id, populate_existing=True)
                        if election is None:
                            continue
                        authorized(election)
                        doc_id, fields = snapshot(election)
                        closed = election.status == 'closed'
                        db.session.rollback()
                        client = MainFirebaseRESTClient()
                        try:
                            if not read_snapshot(client, doc_id, fields):
                                create_verified_document(client, 'election_turnout', doc_id, fields)
                                if not read_snapshot(client, doc_id, fields):
                                    raise RuntimeError('Snapshot readback missing')
                        finally:
                            client.close()
                        reporting_heartbeat(cloud_verified=True)
                        log.info('Aggregate snapshot verified for election %s', election_id)
                        if closed and app.config.get('MAIN_FINAL_TOTALS_ENABLED', False):
                            final_attempt = True
                            _synchronize_aggregate_final_locked(db.session.get(Election, election_id, populate_existing=True))
                            reporting_heartbeat(cloud_verified=True)
                            record_final_status(election_id, "synced")
                except PermissionError as exc:
                    if final_attempt or closed:
                        category = (
                            classify_overview_error(exc)
                            if final_attempt else "blocked"
                        )
                        record_final_status(election_id, category)
                        log.info(
                            "Final reporting status for election %s: %s",
                            election_id, category
                        )
                    log.info('Aggregate reporting or final totals not permitted for election %s', election_id)
                except Exception as exc:
                    if final_attempt or closed:
                        category = (
                            classify_overview_error(exc)
                            if final_attempt else "error"
                        )
                        record_final_status(election_id, category)
                        log.warning(
                            "Final reporting status for election %s: %s",
                            election_id, category
                        )
                    log.warning('Aggregate reporting failed for election %s (%s)', election_id, type(exc).__name__)
                finally:
                    db.session.rollback()
                    db.session.remove()
                    reporting_heartbeat()
        reporting_heartbeat()
        stop_event.wait(60)


def run_reporting(app, stop_event):
    global _overview_running

    with _overview_lock:
        _overview_running = True

    try:
        _run_reporting(app, stop_event)

    finally:
        with _overview_lock:
            _overview_running = False
