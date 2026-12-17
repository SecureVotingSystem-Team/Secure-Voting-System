import os
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession


PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env", override=False)

EXPECTED_PROJECT = "voting-system-ed7f5"

EXPECTED_ACCOUNT = (
    "voting-firestore-sync@"
    "voting-system-ed7f5.iam.gserviceaccount.com"
)

FIRESTORE_SCOPE = "https://www.googleapis.com/auth/datastore"



def verify_credential_permissions(key_path):

    if os.name != "nt":
        raise RuntimeError("Unsupported credential security platform")

    script = r"""
$ErrorActionPreference = 'Stop'

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()

$allowed = @(
    'S-1-5-18',
    'S-1-5-32-544',
    $identity.User.Value
)

foreach ($path in @(
    $env:SV_CREDENTIAL_CHECK_PATH,
    (Split-Path -LiteralPath $env:SV_CREDENTIAL_CHECK_PATH)
)) {
    $acl = Get-Acl -LiteralPath $path

    $owner = $acl.GetOwner(
        [System.Security.Principal.SecurityIdentifier]
    ).Value

    if ($owner -notin $allowed) {
        exit 1
    }

    $rules = $acl.GetAccessRules(
        $true,
        $true,
        [System.Security.Principal.SecurityIdentifier]
    )

    foreach ($rule in $rules) {
        if (
            $rule.AccessControlType -eq 'Allow' -and
            $rule.IdentityReference.Value -notin $allowed
        ) {
            exit 1
        }
    }
}

exit 0
"""

    environment = os.environ.copy()

    environment["SV_CREDENTIAL_CHECK_PATH"] = str(key_path)

    powershell = (
        Path(os.environ["SystemRoot"])
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )

    try:
        result = subprocess.run(
            [
                str(powershell),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script
            ],
            env=environment,
            capture_output=True,
            timeout=15,
            check=False
        )

    except (OSError, subprocess.SubprocessError):
        raise RuntimeError(
            "Credential permission inspection failed"
        ) from None

    if result.returncode != 0:
        raise RuntimeError(
            "Unsafe or unverifiable credential permissions"
        )

    return True


class FirebaseRESTClient:

    def __init__(self):

        raise RuntimeError("LEGACY_FIREBASE_CLIENT_DISABLED")
        self.project_id = os.getenv("FIREBASE_PROJECT_ID")
        self.database_id = os.getenv("FIREBASE_DATABASE_ID")

        if self.project_id != EXPECTED_PROJECT:
            raise RuntimeError("Unexpected Firebase project")

        if self.database_id != "(default)":
            raise RuntimeError("Unexpected Firestore database")

        if os.getenv("FIREBASE_DEMO_ONLY", "").lower() != "true":
            raise RuntimeError("Demonstration-only mode required")

        credential_path = os.getenv("FIREBASE_CREDENTIALS_PATH")

        if not credential_path:
            raise RuntimeError("Firebase credential path missing")

        configured_path = Path(credential_path)

        if not configured_path.is_absolute():
            raise RuntimeError("Absolute credential path required")

        local_appdata = os.getenv("LOCALAPPDATA")

        if not local_appdata:
            raise RuntimeError("LocalAppData unavailable")

        expected_directory = (
            Path(local_appdata).resolve()
            / "SecureVotingSystem"
            / "credentials"
        )

        expected_path = (
            expected_directory
            / "firestore-service-account.json"
        )

        if configured_path != expected_path:
            raise RuntimeError("Unexpected credential path")

        key_path = configured_path.resolve(strict=True)

        if key_path != expected_path:
            raise RuntimeError("Redirected credential path rejected")

        if not key_path.is_file():
            raise RuntimeError("Firebase credential file missing")

        if key_path.suffix.lower() != ".json":
            raise RuntimeError("Invalid credential file format")

        if key_path.is_relative_to(PROJECT_ROOT):
            raise RuntimeError("Credential must remain outside project")

        verify_credential_permissions(key_path)

        self.credentials = (
            service_account.Credentials.from_service_account_file(
                str(key_path),
                scopes=[FIRESTORE_SCOPE]
            )
        )

        if self.credentials.project_id != EXPECTED_PROJECT:
            raise RuntimeError("Credential project mismatch")

        if self.credentials.service_account_email != EXPECTED_ACCOUNT:
            raise RuntimeError("Unexpected service account")

        self.session = AuthorizedSession(self.credentials)

        self.base_url = (
            "https://firestore.googleapis.com/v1/projects/"
            f"{self.project_id}/databases/"
            f"{self.database_id}/documents"
        )

        self.timeout = 15

    @property
    def sync_enabled(self):
        return os.getenv(
            "FIREBASE_SYNC_ENABLED", "false"
        ).lower() == "true"

    def close(self):
        self.session.close()
