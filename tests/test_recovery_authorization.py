"""Isolated administrator authorization integration tests."""

import sys
import types
import sqlite3
import hashlib
import tempfile
import unittest
import importlib.util

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask
from flask_login import LoginManager, UserMixin, login_user

from sqlalchemy import create_engine, Column, Integer, String
from sqlalchemy.orm import declarative_base, Session


ROOT = Path(__file__).resolve().parents[1]

ACTION = "investigate_firebase_persistence_failure"


def load_source(name, path):

    spec = importlib.util.spec_from_file_location(
        name, path
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


def make_stub(name, **attributes):

    module = types.ModuleType(name)

    for key, value in attributes.items():

        setattr(module, key, value)

    return module


Base = declarative_base()


class SyntheticUser(UserMixin, Base):

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)

    role = Column(String(30), nullable=False)


db_stub = SimpleNamespace()


policy = load_source(
    "integration_recovery_policy",
    ROOT / "app" / "agent" / "recovery_policy.py"
)


with patch.dict(sys.modules, {

    "app": types.ModuleType("app"),

    "app.services": types.ModuleType("app.services"),

    "app.agent": types.ModuleType("app.agent"),

    "app.extensions": make_stub(
        "app.extensions",
        db=db_stub
    ),

    "app.models": make_stub(
        "app.models",
        User=SyntheticUser
    ),

    "app.agent.recovery_policy": policy,

    "app.agent.firebase_recovery": make_stub(
        "app.agent.firebase_recovery",
        CATEGORY_ACTIONS={
            "synthetic_persistence_failure": ACTION
        }
    ),

    "app.services.sync_database_guard": make_stub(
        "app.services.sync_database_guard",
        EXPECTED_TRIGGER_SHA256={}
    )

}):

    readonly = load_source(
        "integration_recovery_readonly",
        ROOT / "app" / "services" /
        "sync_recovery_readonly.py"
    )

    with patch.dict(sys.modules, {

        "app.services.sync_recovery_readonly":
            readonly

    }):

        authorization = load_source(
            "integration_recovery_authorization",
            ROOT / "app" / "services" /
            "sync_recovery_authorization.py"
        )


class RecoveryAuthorizationIntegrationTests(
    unittest.TestCase
):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory(
            prefix="synthetic_authorization_"
        )

        self.addCleanup(self.temp.cleanup)

        self.database_path = (
            Path(self.temp.name) / "authorization.db"
        )

        self.engine = create_engine(
            "sqlite:///" +
            self.database_path.as_posix()
        )

        self.addCleanup(self.engine.dispose)

        Base.metadata.create_all(self.engine)

        with Session(self.engine) as session:

            session.add_all([

                SyntheticUser(id=1, role="admin"),

                SyntheticUser(id=2, role="voter"),

                SyntheticUser(id=3, role="admin")

            ])

            session.commit()

        self.session = Session(
            self.engine,
            autoflush=False
        )

        self.addCleanup(self.session.close)

        self.fake_db = SimpleNamespace(

            engine=self.engine,

            session=lambda: self.session

        )

        for module in (authorization, readonly):

            item = patch.object(
                module,
                "db",
                self.fake_db
            )

            item.start()

            self.addCleanup(item.stop)

        self.app = Flask(
            "synthetic_authorization_integration"
        )

        self.app.config.update(

            TESTING=True,

            SECRET_KEY="synthetic-integration-key"

        )

        self.login_manager = LoginManager()

        self.login_manager.init_app(self.app)

        @self.login_manager.user_loader
        def load_user(user_id):

            return self.session.get(
                SyntheticUser,
                int(user_id)
            )


    def request_context(self):

        return self.app.test_request_context(
            "/synthetic-authorization",
            method="POST"
        )


    def login(self, user_id=1):

        user = self.session.get(
            SyntheticUser,
            user_id
        )

        self.assertIsNotNone(user)

        self.assertTrue(
            login_user(user, fresh=True)
        )

        return user


    def authorize(self, action=ACTION):

        return authorization.require_recovery_administrator(
            action
        )


    def test_valid_administrator(self):

        with self.request_context():

            self.login(1)

            self.assertEqual(
                self.authorize(),
                1
            )


    def test_second_administrator(self):

        with self.request_context():

            self.login(3)

            self.assertEqual(
                self.authorize(),
                3
            )


    def test_missing_request_context(self):

        with self.assertRaisesRegex(
            PermissionError,
            "RECOVERY_REQUEST_CONTEXT_REQUIRED"
        ):

            self.authorize()


    def test_unauthenticated_request(self):

        with self.request_context():

            with self.assertRaisesRegex(
                PermissionError,
                "AUTHENTICATION_REQUIRED"
            ):

                self.authorize()


    def test_voter_rejected(self):

        with self.request_context():

            self.login(2)

            with self.assertRaisesRegex(
                PermissionError,
                "ADMIN_REQUIRED"
            ):

                self.authorize()


    def test_unknown_action_rejected(self):

        with self.request_context():

            self.login()

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_ACTION_NOT_ALLOWED"
            ):

                self.authorize("unknown_action")


    def test_invalid_action_types(self):

        with self.request_context():

            self.login()

            for value in (
                None, True, 1, [], {}
            ):

                with self.subTest(value=value):

                    with self.assertRaisesRegex(
                        PermissionError,
                        "RECOVERY_ACTION_NOT_ALLOWED"
                    ):

                        self.authorize(value)


    def test_automatic_action_rejected(self):

        with self.request_context():

            self.login()

            with patch.object(
                authorization,
                "RECOVERY_REVIEW_ACTIONS",
                frozenset({
                    "repeat_health_check"
                })
            ):

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_POLICY_REJECTED"
                ):

                    self.authorize(
                        "repeat_health_check"
                    )


    def test_pending_insert_rejected(self):

        with self.request_context():

            self.login()

            self.session.add(
                SyntheticUser(id=4, role="admin")
            )

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_SESSION_NOT_CLEAN"
            ):

                self.authorize()


    def test_pending_update_rejected(self):

        with self.request_context():

            self.login()

            voter = self.session.get(
                SyntheticUser, 2
            )

            voter.role = "admin"

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_SESSION_NOT_CLEAN"
            ):

                self.authorize()


    def test_pending_delete_rejected(self):

        with self.request_context():

            self.login()

            voter = self.session.get(
                SyntheticUser, 2
            )

            self.session.delete(voter)

            with self.assertRaisesRegex(
                PermissionError,
                "RECOVERY_SESSION_NOT_CLEAN"
            ):

                self.authorize()


    def test_active_database_transaction_rejected(self):

        with self.request_context():

            self.login()

            connection = (
                self.session.connection()
            )

            driver = (
                connection.connection.driver_connection
            )

            driver.execute("BEGIN")

            try:

                with self.assertRaisesRegex(
                    PermissionError,
                    "RECOVERY_ACTIVE_DATABASE_TRANSACTION"
                ):

                    self.authorize()

            finally:

                self.session.rollback()


    def test_revoked_administrator_rejected(self):

        with self.request_context():

            user = self.login()

            with Session(self.engine) as independent:

                stored = independent.get(
                    SyntheticUser, 1
                )

                stored.role = "voter"

                independent.commit()

            self.assertEqual(
                user.role,
                "admin"
            )

            with self.assertRaisesRegex(
                PermissionError,
                "ADMIN_ROLE_REVALIDATION_FAILED"
            ):

                self.authorize()


    def test_deleted_administrator_rejected(self):

        with self.request_context():

            user = self.login()

            with Session(self.engine) as independent:

                stored = independent.get(
                    SyntheticUser, 1
                )

                independent.delete(stored)

                independent.commit()

            self.assertEqual(user.id, 1)

            with self.assertRaisesRegex(
                PermissionError,
                "ADMIN_ROLE_REVALIDATION_FAILED"
            ):

                self.authorize()


    def test_independent_database_failure_sanitized(self):

        with self.request_context():

            self.login()

            with patch.object(
                authorization,
                "Session",
                side_effect=RuntimeError(
                    "SYNTHETIC_INTERNAL_DATABASE_ERROR"
                )
            ):

                with self.assertRaisesRegex(
                    PermissionError,
                    "^RECOVERY_IDENTITY_VERIFICATION_FAILED$"
                ):

                    self.authorize()


    def test_pending_changes_not_autoflushed(self):

        with self.request_context():

            self.login()

            self.session.add(
                SyntheticUser(id=99, role="admin")
            )

            with self.assertRaises(PermissionError):

                self.authorize()

            with Session(self.engine) as independent:

                self.assertIsNone(
                    independent.get(
                        SyntheticUser, 99
                    )
                )

            self.assertEqual(
                len(self.session.new),
                1
            )


    def test_repeated_authorization(self):

        with self.request_context():

            self.login()

            for _ in range(5):

                self.assertEqual(
                    self.authorize(),
                    1
                )


    def test_database_content_preserved(self):

        before = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        with self.request_context():

            self.login()

            self.assertEqual(
                self.authorize(),
                1
            )

        after = hashlib.sha256(
            self.database_path.read_bytes()
        ).hexdigest()

        self.assertEqual(before, after)


if __name__ == "__main__":

    unittest.main(verbosity=2)

