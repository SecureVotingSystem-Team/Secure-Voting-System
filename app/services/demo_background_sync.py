import logging
import os
import sys
import subprocess

from pathlib import Path

from app.extensions import db
from app.models import SyntheticResultOutbox

from app.services.vote_sync_security import (
    require_vote_cloud_demo_environment
)

from interactive_demo_sync import synchronize_demo_results


logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def get_synced_record_count(app):

    with app.app_context():

        try:

            require_vote_cloud_demo_environment()

            return SyntheticResultOutbox.query.filter_by(
                status="synced"
            ).count()

        finally:

            db.session.remove()


def synchronize_totals_snapshot():

    environment = os.environ.copy()

    environment.update({
        "FIREBASE_SYNC_ENABLED": "true",
        "FIREBASE_DEMO_ONLY": "true",
        "VOTE_CLOUD_DEMO_ENABLED": "false",
        "SYNTHETIC_EXPORT_ENABLED": "true"
    })

    environment.pop("INTERACTIVE_DEMO_OPERATOR_TOKEN", None)

    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "verify_fictional_cloud_totals.py")
        ],
        cwd=str(PROJECT_ROOT),
        env=environment,
        capture_output=True,
        text=True,
        timeout=120
    )

    return (
        result.returncode == 0
        and "TOTALS SNAPSHOT:" in result.stdout
    )


def synchronize_evm_receipts():

    environment = os.environ.copy()

    environment.update({
        "FIREBASE_SYNC_ENABLED": "true",
        "FIREBASE_DEMO_ONLY": "true",
        "VOTE_CLOUD_DEMO_ENABLED": "false",
        "SYNTHETIC_EXPORT_ENABLED": "true"
    })

    environment.pop(
        "INTERACTIVE_DEMO_OPERATOR_TOKEN", None
    )

    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "run_fictional_evm_sync.py")
        ],
        cwd=str(PROJECT_ROOT),
        env=environment,
        capture_output=True,
        text=True,
        timeout=60
    )

    return (
        result.returncode == 0
        and "EVM SYNC CYCLE COMPLETED" in result.stdout
    )


def synchronize_evm_final_totals():
    environment = os.environ.copy()

    environment.update({
        "FIREBASE_SYNC_ENABLED": "true",
        "FIREBASE_DEMO_ONLY": "true",
        "VOTE_CLOUD_DEMO_ENABLED": "false",
        "SYNTHETIC_EXPORT_ENABLED": "true"
    })

    environment.pop(
        "INTERACTIVE_DEMO_OPERATOR_TOKEN", None
    )

    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "run_fictional_evm_totals.py")
        ],
        cwd=str(PROJECT_ROOT),
        env=environment,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0:
        return False

    return "EVM TOTALS CYCLE COMPLETED" in result.stdout


def run_demo_background_sync(stop_event, app):

    last_snapshot_count = None

    while not stop_event.is_set():

        try:
            if not synchronize_evm_receipts():
                logger.warning("EVM receipt synchronization failed.")
        except Exception:
            logger.warning("EVM receipt synchronization interrupted.")


        try:

            if not synchronize_demo_results():

                logger.warning(
                    "Fictional export cycle failed."
                )

            else:

                current_count = get_synced_record_count(app)

                if current_count != last_snapshot_count:

                    if synchronize_totals_snapshot():

                        last_snapshot_count = current_count

                        logger.info(
                            "Fictional totals snapshot synchronized."
                        )

                    else:

                        logger.warning(
                            "Fictional totals snapshot failed."
                        )

        except Exception:

            logger.warning(
                "Fictional synchronization cycle interrupted."
            )

        try:
            if not synchronize_evm_final_totals():
                logger.warning(
                    "EVM final totals synchronization failed."
                )
        except Exception:
            logger.warning(
                "EVM final totals synchronization interrupted."
            )

        stop_event.wait(10)
