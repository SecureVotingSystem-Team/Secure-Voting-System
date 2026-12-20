
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables before importing application modules.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

from flask import Flask, render_template

from config import Config
from app.extensions import db, login_manager




def validate_vote_demo_startup(app):

    from sqlalchemy.engine import make_url

    from app.services.vote_sync_security import (
        vote_cloud_demo_enabled,
        EXPECTED_DEMO_DATABASE
    )

    enabled = vote_cloud_demo_enabled()

    app.config["VOTE_CLOUD_DEMO_ENABLED"] = enabled

    url = make_url(
        app.config["SQLALCHEMY_DATABASE_URI"]
    )

    if url.get_backend_name() != "sqlite":

        raise RuntimeError(
            "SQLite database required."
        )

    if not url.database or url.database == ":memory:":

        raise RuntimeError(
            "File database required."
        )

    database = Path(url.database)

    if not database.is_absolute():

        database = Path(app.instance_path) / database

    expected = EXPECTED_DEMO_DATABASE

    same_demo = (
        database.resolve() == expected.resolve()
    )

    if database.exists() and expected.exists():

        same_demo = (
            same_demo or database.samefile(expected)
        )

    if enabled:

        if url.query:
            raise RuntimeError(
                "Unsupported demonstration database URL."
            )

        if not Path(url.database).is_absolute():
            raise RuntimeError(
                "Absolute demonstration database path required."
            )

        if not same_demo:
            raise RuntimeError(
                "Demonstration database required."
            )

        if expected.is_symlink() or not expected.is_file():
            raise RuntimeError(
                "Invalid demonstration database."
            )

        original = (
            PROJECT_ROOT / "instance" / "secure_voting.db"
        )

        if original.exists() and expected.samefile(original):

            raise RuntimeError(
                "Original database cannot be used for demonstration."
            )

    elif same_demo:

        raise RuntimeError(
            "Demonstration database requires explicit demo mode."
        )


def create_app():
    """Create the full Secure Voting System application."""

    from app.models import (
        User,
        Election,
        Candidate,
        WebAuthnCredential,
        FaceCredential
    )

    from app.routes.cctv import cctv_bp

    app = Flask(__name__)

    app.config.from_object(Config)

    validate_vote_demo_startup(app)

    # Phase 11: Application security hardening
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax"
    )

    @app.after_request
    def apply_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response



    # Phase 11: Centralized CSRF protection
    from flask_wtf.csrf import CSRFProtect

    app.config["WTF_CSRF_HEADERS"] = ["X-CSRFToken"]
    CSRFProtect(app)

    db.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    from app.routes import (
        auth_bp,
        admin_bp,
        voting_bp
    )

    # Phase 11: Authentication rate limiting
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        default_limits=[],
        storage_uri="memory://",
        headers_enabled=True
    )

    auth_limits = {
        "login": "5 per minute",
        "register": "5 per minute",
        "biometric_face_login": "10 per minute",
        "biometric_face_register": "5 per minute",
        "admin_register": "5 per minute"
    }

    @app.errorhandler(429)
    def authentication_rate_limit_exceeded(error):
        response = error.get_response()
        response.set_data(
            '{"success": false, "message": '
            '"Too many requests. Please try again later."}'
        )
        response.content_type = "application/json"
        return response

    app.register_blueprint(auth_bp)

    for endpoint, limit in auth_limits.items():
        endpoint_name = f"auth.{endpoint}"
        app.view_functions[endpoint_name] = limiter.limit(
            limit,
            methods=["POST"]
        )(app.view_functions[endpoint_name])


    app.register_blueprint(admin_bp)
    app.register_blueprint(voting_bp)
    app.register_blueprint(cctv_bp)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    with app.app_context():

        if app.config["VOTE_CLOUD_DEMO_ENABLED"]:

            from app.services.vote_sync_security import (
                require_vote_cloud_demo_environment
            )

            try:

                require_vote_cloud_demo_environment()

            finally:

                db.session.remove()

        else:

            excluded_tables = {
                "vote_sync_queue",
                "vote_sync_authorizations",
                "synthetic_result_outbox"
            }

            normal_tables = [
                table
                for table in db.metadata.sorted_tables
                if table.name not in excluded_tables
            ]

            db.metadata.create_all(
                bind=db.engine,
                tables=normal_tables
            )
            from app.services.local_test_election_cleanup import initialize_local_test_registry
            initialize_local_test_registry(db.engine)

    @app.route("/")
    def home():
        return render_template("home.html")

    return app



def create_monitoring_app():
    """Create a lightweight, read-only monitoring application."""

    import sqlite3
    from sqlalchemy.engine import make_url

    app = Flask(__name__)
    app.config.from_object(Config)

    database_url = make_url(
        app.config["SQLALCHEMY_DATABASE_URI"]
    )

    if database_url.get_backend_name() != "sqlite":
        raise RuntimeError(
            "Monitoring requires a SQLite database."
        )

    if not database_url.database:
        raise RuntimeError(
            "Monitoring database path is missing."
        )

    database_path = Path(database_url.database)

    if not database_path.is_absolute():
        database_path = (
            Path(app.instance_path) / database_path
        )

    database_path = database_path.resolve()


    readonly_uri = database_path.as_uri() + "?mode=ro"

    def readonly_connection():
        return sqlite3.connect(
            readonly_uri,
            uri=True,
            timeout=5,
            check_same_thread=False
        )

    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "creator": readonly_connection
    }

    db.init_app(app)

    return app

