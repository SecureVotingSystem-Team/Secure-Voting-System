import os
import sys
import subprocess
from pathlib import Path
from datetime import datetime

from app.services.vote_sync_security import (
    require_vote_cloud_demo_environment
)

from app.services.vote_sync_payload import (
    validate_fictional_identity,
    validate_fictional_dataset
)

from flask_login import current_user, login_fresh


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def verify_demo_cloud_totals():

    require_vote_cloud_demo_environment()

    if not current_user.is_authenticated:
        raise PermissionError("AUTHENTICATION_REQUIRED")

    if current_user.role != "admin" or not login_fresh():
        raise PermissionError("ADMIN_REQUIRED")

    validate_fictional_identity(current_user)
    validate_fictional_dataset(1)

    env = os.environ.copy()

    env["SYNTHETIC_EXPORT_ENABLED"] = "true"
    env["FIREBASE_DEMO_ONLY"] = "true"
    env["VOTE_CLOUD_DEMO_ENABLED"] = "false"
    env["FIREBASE_SYNC_ENABLED"] = "true"

    env.pop("INTERACTIVE_DEMO_OPERATOR_TOKEN", None)

    try:

        result = subprocess.run(
            [
                sys.executable,
                str(PROJECT_ROOT / "verify_fictional_cloud_totals.py")
            ],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120
        )

        if result.returncode != 0:
            return {
                "success": False,
                "message": "Cloud verification failed. Please retry."
            }

        counts = {}

        candidates = [
            "Fictional Candidate A",
            "Fictional Candidate B",
            "Fictional Candidate C"
        ]

        for line in result.stdout.splitlines():

            for candidate in candidates:

                if line.startswith(candidate + ":"):

                    counts[candidate] = int(
                        line.split(":", 1)[1].strip()
                    )

        if set(counts) != set(candidates):
            raise ValueError("INCOMPLETE_VERIFICATION_RESULT")

        if any(total < 0 for total in counts.values()):
            raise ValueError("INVALID_TOTAL")

        return {
            "success": True,
            "counts": counts,
            "total": sum(counts.values()),
            "verified_at": datetime.now().strftime(
                "%d-%m-%Y %I:%M:%S %p"
            )
        }

    except (subprocess.TimeoutExpired, OSError, ValueError):

        return {
            "success": False,
            "message": "Cloud verification could not be completed."
        }
