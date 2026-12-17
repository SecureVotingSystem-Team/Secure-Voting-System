from app.extensions import db

from app.services.synthetic_export_authorization import (
    require_synthetic_export_authorization
)

from app.services.vote_sync_security import (
    verify_fictional_database_identity
)

from app.services.synthetic_outbox_guard import (
    verify_synthetic_outbox_triggers
)

from app.services.sync_worker_lock import (
    require_execution_lock
)

from app.services.synthetic_sync_processor import (
    LOCK_PATH
)


def require_standalone_export_environment():

    require_synthetic_export_authorization()

    require_execution_lock(LOCK_PATH)

    verify_fictional_database_identity()

    connection = db.session.connection()

    driver = connection.connection.driver_connection

    verify_synthetic_outbox_triggers(driver)

    return True
