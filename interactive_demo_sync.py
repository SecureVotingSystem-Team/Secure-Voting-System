import os
import sys
import subprocess

from pathlib import Path


def synchronize_demo_results():

    environment = os.environ.copy()

    environment.update({
        "FIREBASE_SYNC_ENABLED": "true",
        "FIREBASE_DEMO_ONLY": "true",
        "VOTE_CLOUD_DEMO_ENABLED": "false",
        "SYNTHETIC_EXPORT_ENABLED": "true"
    })

    environment.pop("INTERACTIVE_DEMO_OPERATOR_TOKEN", None)

    launcher = (
        Path(__file__).resolve().parent
        / "run_interactive_demo_export.py"
    )

    result = subprocess.run(
        [
            sys.executable,
            str(launcher),
            "--fictional-only"
        ],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0:
        return False

    return True
