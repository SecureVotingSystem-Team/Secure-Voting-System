"""Unified background service lifecycle management."""

import os
import logging
import threading
import time


logger = logging.getLogger(__name__)


def publish_firebase_health(status, error_code=None):

    try:

        from app.services.firebase_runtime_health import (
            record_worker_health
        )

        record_worker_health(status, error_code)

    except Exception:
        # Monitoring must not interrupt local services.
        pass


class SystemRuntime:

    def __init__(self, app):

        self.app = app
        self.stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()
        self._threads = {}
        self._started = False

    def _run_monitoring(self):

        try:

            from monitor_runner import main

            result = main(
                argv=["--interval", "10"],
                stop_event=self.stop_event
            )

            if result != 0:

                logger.warning(
                    "Central AI monitoring exited with a nonzero status."
                )

            elif not self.stop_event.is_set():

                logger.warning(
                    "Central AI monitoring stopped unexpectedly."
                )

        except Exception:

            logger.error(
                "Central AI monitoring failed. Local application remains available."
            )

    def _run_firebase(self):

        try:

            from app.services.sync_worker import run_sync_worker

            result = run_sync_worker(
                self.app,
                stop_event=self.stop_event,
                poll_interval=10,
                batch_size=10
            )

            status = result.get("status")

            if status == "STOPPED" and not self.stop_event.is_set():

                publish_firebase_health(
                    "FAILED",
                    "UNEXPECTED_WORKER_STOP"
                )

            else:

                publish_firebase_health(
                    status,
                    result.get("error_code")
                )

            if status == "STOPPED":

                logger.info("Firebase synchronization worker stopped.")

            elif status == "DISABLED":

                logger.info("Firebase synchronization is disabled.")

            else:

                logger.warning(
                    "Firebase synchronization worker paused. Local voting remains available."
                )

        except Exception:

            publish_firebase_health(
                "FAILED",
                "WORKER_RUNTIME_FAILED"
            )

            logger.error(
                "Firebase synchronization failed. Local voting remains available."
            )


    def _run_main_firebase(self):

        from app.services.main_firebase_health import (
            publish_main_firebase_health
        )

        try:
            self._run_main_firebase_impl()

        except Exception:
            logger.error(
                "Main Firebase worker terminated unexpectedly."
            )

        finally:
            status = self.app.extensions.get(
                "main_firebase_status", {}
            )

            self.app.extensions["main_firebase_status"] = {
                **status,
                "worker_running": False
            }

            publish_main_firebase_health(
                self.app.extensions["main_firebase_status"]
            )

    def _run_main_firebase_impl(self):

        from app.services.main_firebase_health import (
            publish_main_firebase_health
        )

        from app.extensions import db

        from app.services.main_firebase_rest import (
            synchronize_main_final_totals,
            synchronize_main_receipts
        )

        from app.services.main_firebase_store import (
            load_sync_states,
            save_sync_state
        )

        stored_states = load_sync_states()

        authorized_ids = set(
            self.app.config.get(
                "MAIN_AUTHORIZED_ELECTION_IDS", ()
            )
        )

        retry_counts = {
            election_id: state["retry_count"]
            for election_id, state in stored_states.items()
            if election_id in authorized_ids
        }

        completed = set()
        blocked = set()
        retry_delay = 10
        retry_attempts = sum(retry_counts.values())

        last_success = max(
            (
                state["last_success"]
                for election_id, state in stored_states.items()
                if election_id in authorized_ids
                and state.get("last_success")
            ),
            default=None
        )
        from datetime import datetime, timezone

        while not self.stop_event.is_set():

            retry_required = False

            with self.app.app_context():

                election_ids = self.app.config.get(
                    "MAIN_AUTHORIZED_ELECTION_IDS", ()
                )

                for election_id in election_ids:

                    if self.stop_event.is_set():
                        break

                    if election_id in completed or election_id in blocked:
                        continue

                    try:

                        result = synchronize_main_final_totals(
                            election_id
                        )

                        if (
                            result.get("status") == "synced"
                            and self.app.config.get(
                                "BALLOT_BACKUP_QUEUE_ENABLED", False
                            )
                        ):
                            receipt_result = synchronize_main_receipts(
                                election_id
                            )

                            if receipt_result.get("status") != "synced":
                                raise RuntimeError(
                                    "RECEIPT_SYNC_INCOMPLETE"
                                )

                        if result.get("status") == "synced":

                            save_sync_state(
                                election_id,
                                "synced",
                                retry_counts.get(election_id, 0)
                            )

                            completed.add(election_id)
                            last_success = datetime.now(
                                timezone.utc
                            ).isoformat()

                            logger.info(
                                "Main Firebase final totals synchronized."
                            )

                    except Exception as error:
                        from app.services.main_firebase_retry import (
                            classify_main_firebase_error
                        )

                        action, code = classify_main_firebase_error(error)

                        if action == "retry":
                            retry_required = True
                            retry_attempts += 1

                            retry_counts[election_id] = (
                                retry_counts.get(election_id, 0) + 1
                            )

                            save_sync_state(
                                election_id,
                                "pending",
                                retry_counts[election_id],
                                code
                            )

                            logger.warning(
                                "Main Firebase temporary failure: %s",
                                code
                            )

                        elif action == "blocked":
                            save_sync_state(
                                election_id,
                                "blocked",
                                retry_counts.get(election_id, 0),
                                code
                            )

                            blocked.add(election_id)

                            logger.error(
                                "Main Firebase export blocked: %s",
                                code
                            )


                    finally:

                        db.session.rollback()
                        db.session.remove()

            self.app.extensions["main_firebase_status"] = {
                "synced": len(completed),
                "blocked": len(blocked),
                "pending": len(
                    set(election_ids) - completed - blocked
                ),
                "retry_attempts": retry_attempts,
                "retrying": retry_required,
                "last_success": last_success,
                "worker_running": True
            }

            publish_main_firebase_health(
                self.app.extensions["main_firebase_status"]
            )

            if retry_required:

                self.stop_event.wait(retry_delay)

                retry_delay = min(
                    retry_delay * 2, 300
                )

            else:

                retry_delay = 10
                self.stop_event.wait(10)

        status = self.app.extensions.get(
            "main_firebase_status", {}
        )
        self.app.extensions["main_firebase_status"] = {
            **status, "worker_running": False
        }

        publish_main_firebase_health(
            self.app.extensions["main_firebase_status"]
        )

        logger.info("Main Firebase worker stopped.")

    def _non_secret_worker_allowed(self):

        config = self.app.config

        return (
            config.get("NON_SECRET_WORKER_ENABLED", False)
            and config.get("NON_SECRET_VOTING_ENABLED", False)
            and config.get("NON_SECRET_FIREBASE_SYNC_ENABLED", False)
            and config.get("MAIN_FIREBASE_SYNC_ENABLED", False)
            and bool(
                config.get(
                    "NON_SECRET_AUTHORIZED_ELECTION_IDS", ()
                )
            )
            and os.getenv(
                "MAIN_FIREBASE_SYNC_ENABLED", "false"
            ).lower() == "true"
            and not config.get(
                "VOTE_CLOUD_DEMO_ENABLED", False
            )
            and os.getenv(
                "VOTE_CLOUD_DEMO_ENABLED", "false"
            ).lower() == "false"
            and os.getenv(
                "FIREBASE_SYNC_ENABLED", "false"
            ).lower() == "false"
            and os.getenv(
                "SYNTHETIC_EXPORT_ENABLED", "false"
            ).lower() == "false"
        )


    def _run_non_secret_firebase(self):

        from app.extensions import db

        from app.services.non_secret_firebase_sync import (
            get_pending_non_secret_records,
            synchronize_non_secret_record,
            send_non_secret_document
        )

        from app.services.non_secret_totals_sync import (
            process_non_secret_final_totals
        )

        from time import monotonic
        from datetime import datetime, timezone, timedelta

        from app.services.non_secret_totals_store import (
            load_totals_states,
            save_totals_state
        )

        totals_completed = set()
        totals_blocked = set()
        totals_retry_counts = {}
        totals_next_retry = {}

        stored_states = load_totals_states()

        for election_id, state in stored_states.items():

            if state["status"] == "blocked":
                totals_blocked.add(election_id)

            elif state["status"] == "pending":

                totals_retry_counts[election_id] = (
                    state["retry_count"]
                )

                if state["next_retry_at"]:

                    retry_at = datetime.fromisoformat(
                        state["next_retry_at"]
                    )

                    remaining = max(
                        0,
                        (
                            retry_at - datetime.now(timezone.utc)
                        ).total_seconds()
                    )

                    totals_next_retry[election_id] = (
                        monotonic() + remaining
                    )

        logger = logging.getLogger(__name__)

        interval = max(
            1,
            int(self.app.config.get(
                "NON_SECRET_SYNC_INTERVAL", 10
            ))
        )

        while not self.stop_event.is_set():

            if not self._non_secret_worker_allowed():
                break

            with self.app.app_context():

                election_ids = tuple(
                    self.app.config.get(
                        "NON_SECRET_AUTHORIZED_ELECTION_IDS", ()
                    )
                )

                for election_id in election_ids:

                    if self.stop_event.is_set():
                        break

                    try:

                        records = get_pending_non_secret_records(
                            election_id
                        )

                        record_ids = [
                            record.id for record in records
                        ]

                        db.session.rollback()

                        for record_id in record_ids:

                            if self.stop_event.is_set():
                                break

                            if not self._non_secret_worker_allowed():
                                break

                            try:
                                synchronize_non_secret_record(
                                    record_id,
                                    send_non_secret_document
                                )

                            except Exception:
                                db.session.rollback()

                                logger.warning(
                                    "Non-secret synchronization "
                                    "attempt failed."
                                )


                        if (
                            not self.stop_event.is_set()
                            and self._non_secret_worker_allowed()
                            and election_id not in totals_completed
                            and election_id not in totals_blocked
                            and monotonic() >= totals_next_retry.get(
                                election_id, 0
                            )
                        ):

                            result = process_non_secret_final_totals(
                                election_id
                            )

                            status = result.get("status")

                            if status == "synced":

                                save_totals_state(
                                    election_id,
                                    "synced"
                                )

                                totals_completed.add(election_id)

                                totals_retry_counts.pop(
                                    election_id, None
                                )

                                totals_next_retry.pop(
                                    election_id, None
                                )

                                logger.info(
                                    "Non-secret final totals synchronized."
                                )

                            elif status == "blocked":

                                save_totals_state(
                                    election_id,
                                    "blocked",
                                    retry_count=totals_retry_counts.get(
                                        election_id, 0
                                    ),
                                    last_error=result.get("error")
                                )

                                totals_blocked.add(election_id)

                                logger.warning(
                                    "Non-secret final totals blocked."
                                )

                            elif status == "retry":

                                attempts = totals_retry_counts.get(
                                    election_id, 0
                                ) + 1

                                totals_retry_counts[election_id] = attempts

                                delay = min(
                                    300,
                                    10 * (2 ** min(attempts - 1, 5))
                                )

                                save_totals_state(
                                    election_id,
                                    "pending",
                                    retry_count=attempts,
                                    last_error=result.get("error"),
                                    next_retry_at=(
                                        datetime.now(timezone.utc)
                                        + timedelta(seconds=delay)
                                    )
                                )

                                totals_next_retry[election_id] = (
                                    monotonic() + delay
                                )

                    except Exception:
                        db.session.rollback()

                        logger.warning(
                            "Non-secret queue processing failed."
                        )

                    finally:
                        db.session.rollback()
                        db.session.remove()

            if self.stop_event.wait(interval):
                break

    def _start_thread(self, name, target):

        try:

            thread = threading.Thread(
                name=name,
                target=target,
                daemon=False
            )

            thread.start()

            self._threads[name] = thread

            logger.info(
                "%s background thread launched.",
                name
            )

            return True

        except Exception:

            logger.error(
                "%s background thread could not start.",
                name
            )

            return False

    def start(self):

        with self._lifecycle_lock:

            if self._started or self.stop_event.is_set():

                return False

            self._started = True

            self._start_thread(
                "CentralAI",
                self._run_monitoring
            )

            sync_enabled = os.getenv(
                "FIREBASE_SYNC_ENABLED", ""
            ).lower() == "true"

            demo_only = os.getenv(
                "FIREBASE_DEMO_ONLY", ""
            ).lower() == "true"

            fictional_demo = (
                os.getenv("VOTE_CLOUD_DEMO_ENABLED", "").lower() == "true"
                and demo_only
                and not sync_enabled
                and os.getenv("SYNTHETIC_EXPORT_ENABLED", "").lower() == "false"
            )

            if fictional_demo:

                from app.services.vote_sync_security import (
                    require_vote_cloud_demo_environment
                )

                with self.app.app_context():
                    require_vote_cloud_demo_environment()

                from app.services.demo_background_sync import (
                    run_demo_background_sync
                )

                self._start_thread(
                    "FictionalDemoSync",
                    lambda: run_demo_background_sync(self.stop_event, self.app)
                )


            main_sync_enabled = (
                self.app.config.get(
                    "MAIN_FIREBASE_SYNC_ENABLED", False
                )
                and self.app.config.get(
                    "MAIN_FINAL_TOTALS_ENABLED", False
                )
                and os.getenv(
                    "MAIN_FIREBASE_SYNC_ENABLED", "false"
                ).lower() == "true"
                and not sync_enabled
                and not fictional_demo
                and os.getenv(
                    "VOTE_CLOUD_DEMO_ENABLED", "false"
                ).lower() == "false"
            )

            if main_sync_enabled:

                self._start_thread(
                    "MainFirebaseSync",
                    self._run_main_firebase
                )

            if self._non_secret_worker_allowed():
                self._start_thread(
                    "NonSecretFirebaseSync",
                    self._run_non_secret_firebase
                )

            if not sync_enabled:

                publish_firebase_health("DISABLED")

                logger.info(
                    "Firebase synchronization disabled by configuration."
                )

            elif not demo_only:

                publish_firebase_health(
                    "BLOCKED",
                    "DEMO_MODE_REQUIRED"
                )

                logger.warning(
                    "Firebase synchronization blocked: synthetic-only mode required."
                )

            else:

                publish_firebase_health("STARTING")

                firebase_started = self._start_thread(
                    "FirebaseSync",
                    self._run_firebase
                )

                if not firebase_started:

                    publish_firebase_health(
                        "FAILED",
                        "WORKER_START_FAILED"
                    )

            return True

    def stop(self, timeout=60):

        if type(timeout) is not int or timeout < 0:

            raise ValueError("INVALID_SHUTDOWN_TIMEOUT")

        with self._lifecycle_lock:

            self.stop_event.set()

            threads = list(self._threads.items())

        deadline = time.monotonic() + timeout

        for name, thread in threads:

            if thread is threading.current_thread():

                continue

            remaining = max(
                0,
                deadline - time.monotonic()
            )

            thread.join(timeout=remaining)

        remaining_services = [
            name
            for name, thread in threads
            if thread.is_alive()
        ]

        if remaining_services:

            logger.warning(
                "Background services still completing active operations: %s",
                ", ".join(remaining_services)
            )

        else:

            logger.info(
                "All managed background services stopped."
            )

        return {
            "stopped": not remaining_services,
            "remaining_services": remaining_services
        }

    def service_status(self):

        with self._lifecycle_lock:

            return {
                name: thread.is_alive()
                for name, thread in self._threads.items()
            }
