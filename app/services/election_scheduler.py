"""Automatic scheduling for ordinary secret elections."""

import logging
from datetime import datetime

from app.extensions import db
from app.models import Election
from app.services.demo_election_service import is_registered_demo

logger = logging.getLogger(__name__)


def scheduled_status(start_date, end_date, now=None):
    now = now or datetime.now()

    if now >= end_date:
        return "closed"

    if now >= start_date:
        return "active"

    return "draft"


def update_election_statuses():
    from app.routes.admin import FICTIONAL_ELECTION_TITLE
    from app.services.vote_sync_security import vote_cloud_demo_enabled

    if vote_cloud_demo_enabled():
        return

    now = datetime.now()

    elections = Election.query.filter(
        Election.privacy_mode == "secret",
        Election.status.in_(("draft", "active"))
    ).all()

    changed = 0

    for election in elections:

        if election.title == FICTIONAL_ELECTION_TITLE:
            continue

        if is_registered_demo(election.id):
            continue

        desired = scheduled_status(
            election.start_date,
            election.end_date,
            now
        )

        if election.status != desired:
            updated = Election.query.filter_by(
                id=election.id,
                status=election.status,
                privacy_mode="secret",
                start_date=election.start_date,
                end_date=election.end_date
            ).update(
                {"status": desired},
                synchronize_session=False
            )

            changed += updated

    if changed:
        db.session.commit()
        logger.info(
            "Automatic election status updates: %s",
            changed
        )
    else:
        db.session.rollback()


def run_scheduler(app, stop_event):
    while not stop_event.is_set():

        with app.app_context():
            try:
                update_election_statuses()

            except Exception:
                db.session.rollback()
                logger.exception(
                    "Election scheduler update failed"
                )

            finally:
                db.session.remove()

        stop_event.wait(2)
