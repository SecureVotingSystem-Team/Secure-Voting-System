"""Secure Voting System unified application entry point."""

import logging
import threading
import time

from pathlib import Path
from urllib.request import urlopen
from dotenv import load_dotenv

load_dotenv(
    Path(__file__).resolve().parent / ".env",
    override=False
)

from app import create_app
from waitress import create_server

app = create_app()

logger = logging.getLogger(__name__)


def start_background_when_ready(runtime):

    deadline = time.monotonic() + 60

    while not runtime.stop_event.is_set():

        if time.monotonic() >= deadline:

            logger.error(
                "Application readiness could not be verified. "
                "Background services were not started."
            )

            return

        try:

            with urlopen(
                "http://127.0.0.1:5000/",
                timeout=2
            ) as response:

                ready = response.status == 200

        except Exception:

            ready = False

        if ready:

            if runtime.stop_event.is_set():

                return

            try:

                runtime.start()

            except Exception:

                logger.error(
                    "Background service startup failed. "
                    "Local voting application will continue."
                )

            return

        runtime.stop_event.wait(0.5)


def main():

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    runtime = None
    readiness_thread = None
    server = None
    reporting_thread = None
    reporting_stop = threading.Event()
    scheduler_stop = threading.Event()
    scheduler_thread = None


    print("============================================", flush=True)
    print(" SECURE VOTING SYSTEM - UNIFIED STARTUP", flush=True)
    print("============================================", flush=True)

    try:

        server = create_server(
            app,
            host="127.0.0.1",
            port=5000,
            threads=8
        )

        try:

            from app.services.system_runtime import SystemRuntime

            runtime = SystemRuntime(app)

            readiness_thread = threading.Thread(
                target=start_background_when_ready,
                args=(runtime,),
                name="SystemReadiness",
                daemon=False
            )

            readiness_thread.start()

        except Exception:

            logger.error(
                "Background service initialization failed. "
                "Local voting application will continue."
            )

        print(
            "Secure Voting System starting with Waitress",
            flush=True
        )

        print(
            "Application URL: http://localhost:5000",
            flush=True
        )

        from app.services.cloud_aggregate_reporting import run_reporting
        reporting_thread = threading.Thread(target=run_reporting, args=(app, reporting_stop), name="AggregateReporting", daemon=True)
        from app.services.election_scheduler import (
            update_election_statuses,
            run_scheduler
        )
        from app.extensions import db

        with app.app_context():
            try:
                update_election_statuses()
            except Exception:
                db.session.rollback()
                logger.exception("Initial election scheduling failed")
            finally:
                db.session.remove()

        scheduler_thread = threading.Thread(
            target=run_scheduler,
            args=(app, scheduler_stop),
            name="ElectionScheduler",
            daemon=True
        )

        scheduler_thread.start()

        reporting_thread.start()
        server.run()

    except KeyboardInterrupt:

        logger.info("Application shutdown requested.")

    finally:

        scheduler_stop.set()

        if scheduler_thread is not None:
            scheduler_thread.join(timeout=10)

        reporting_stop.set()
        if reporting_thread is not None:
            reporting_thread.join(timeout=20)

        if runtime is not None:

            runtime.stop_event.set()

        try:

            if server is not None:

                server.close()

        finally:

            if (
                readiness_thread is not None
                and readiness_thread.ident is not None
            ):

                readiness_thread.join(timeout=5)

            if runtime is not None:

                try:

                    result = runtime.stop(timeout=60)

                    if not result["stopped"]:

                        logger.warning(
                            "Waiting for active background operations to finish."
                        )

                except Exception:

                    logger.error(
                        "Background service shutdown could not be fully verified."
                    )

            logger.info("Application server lifecycle ended.")


if __name__ == "__main__":

    main()
