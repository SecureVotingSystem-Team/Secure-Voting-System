"""Read-only administration metrics; no ballot-to-voter linkage."""
from app.models import User, Election, Vote, VoterParticipation, NonSecretVote
from app.extensions import db
from app.services.main_backup_security import require_main_backup_environment
from app.services.main_firebase_rest import MainFirebaseRESTClient
from flask import current_app


def dashboard_snapshot(election):
    voters = User.query.filter_by(role='voter').order_by(User.username).all()
    participants = {r.user_id for r in VoterParticipation.query.filter_by(election_id=election.id).all()}
    votes = Vote.query.filter_by(election_id=election.id).count()
    synced = NonSecretVote.query.filter_by(election_id=election.id, status='synced').count()
    from app.services.cloud_aggregate_reporting import dashboard_status
    cloud = dashboard_status(election)
    local_results = []
    local_status = 'Available after election closure'

    if election.status == 'closed':
        try:
            from app.services.evm_candidate_totals import calculate_evm_candidate_totals

            final = calculate_evm_candidate_totals(
                election.id, for_export=False
            )

            total = final['total_votes']

            local_results = [
                dict(
                    name=r['candidate_name'],
                    count=r['total_votes'],
                    percent=round(100*r['total_votes']/total, 1) if total else 0
                )
                for r in final['candidate_totals']
            ]

            local_results.sort(key=lambda r: -r['count'])
            local_status = 'Final results calculated from local ballots'

        except Exception:
            current_app.logger.exception('Local final result calculation failed')
            local_status = 'Local final results unavailable'

    return dict(local_results=local_results, local_status=local_status, cloud=cloud, registered=len(voters), completed=sum(v.id in participants for v in voters),
                votes=votes, synced=synced, sync_percent=round(100*synced/votes,1) if votes and election.privacy_mode=='non_secret' else None,
                roster=[dict(name=v.username, voted=v.id in participants) for v in voters])


def read_cloud_results(election):
    if election.status != 'closed':
        return 'Available after election closure', []
    client = None
    try:
        from app.services.cloud_aggregate_reporting import authorized
        authorized(election)
        nonsecret = False
        client = MainFirebaseRESTClient()
        collection = 'main_non_secret_results' if nonsecret else 'main_election_results'
        path = f'{collection}/ELECTION-{election.id}-FINAL'
        response = client.session.get(f'{client.base_url}/{path}', timeout=client.timeout, allow_redirects=False)
        if response.status_code == 404:
            if Vote.query.filter_by(election_id=election.id).count() < 10:
                return 'Cloud export withheld: fewer than 10 votes', []
            return 'Final results not uploaded', []
        if response.status_code != 200:
            return f'Cloud read failed (HTTP {response.status_code})', []
        doc = response.json()
        if doc['name'] != f'projects/{client.project_id}/databases/{client.database_id}/documents/{path}':
            raise ValueError('Wrong document')
        f = doc['fields']
        if int(f['election_id']['integerValue']) != election.id or f['election_status']['stringValue'] != 'closed':
            raise ValueError('Wrong election')
        if nonsecret:
            rows = [dict(name=x['mapValue']['fields']['candidate_name']['stringValue'], count=int(x['mapValue']['fields']['total_votes']['integerValue'])) for x in f['candidate_totals']['arrayValue']['values']]
        else:
            rows = [dict(name=k,count=int(v['integerValue'])) for k,v in f['candidate_totals']['mapValue']['fields'].items()]
        total = int(f['total_votes']['integerValue'])
        if any(r['count'] < 0 for r in rows) or sum(r['count'] for r in rows) != total or total != Vote.query.filter_by(election_id=election.id).count():
            raise ValueError('Totals mismatch')
        for r in rows:
            r['percent'] = round(100*r['count']/total,1) if total else 0
        return 'Cloud results retrieved', sorted(rows,key=lambda r:-r['count'])
    except PermissionError:
        return 'Cloud synchronization disabled or unauthorized', []
    except Exception:
        return 'Cloud results unavailable or inconsistent', []
    finally:
        if client is not None:
            client.close()
