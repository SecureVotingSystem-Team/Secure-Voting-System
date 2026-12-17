import os


def require_synthetic_export_authorization():

    if os.getenv(
        "SYNTHETIC_EXPORT_ENABLED", "false"
    ).lower() != "true":

        raise PermissionError(
            "SYNTHETIC_EXPORT_DISABLED"
        )

    if os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() != "true":

        raise PermissionError(
            "SYNTHETIC_ONLY_MODE_REQUIRED"
        )

    if os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() != "true":

        raise PermissionError(
            "FIREBASE_SYNC_DISABLED"
        )

    if os.getenv(
        "VOTE_CLOUD_DEMO_ENABLED", ""
    ).lower() != "false":

        raise PermissionError(
            "STANDALONE_EXPORT_MODE_REQUIRED"
        )

    return True
