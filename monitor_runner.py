"""Standalone operational monitoring process (Phase 5 reliability hardening)."""

import argparse
import json
import logging
import msvcrt
import os
import sqlite3
import time
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app import create_monitoring_app
from app.agent.monitoring_agent import run_monitoring_agent
from app.agent.diagnosis_engine import diagnose_system
from app.agent.incident_analyzer import analyze_incident_history
from app.agent.decision_engine import make_decision
from app.agent.recovery_controller import run_recovery_controller
from app.agent.component_coordinator import coordinate_components
from app.tools.health_snapshot import (
    save_health_snapshot,
    sanitize_firebase_snapshot,
)
from app.tools.incident_store import cleanup_old_incidents, record_incidents

PROJECT_ROOT = Path(__file__).resolve().parent
LOG_DIRECTORY = PROJECT_ROOT / "monitor_logs"
LOG_FILE = LOG_DIRECTORY / "health_monitor.log"
LOCK_FILE = LOG_DIRECTORY / "monitor_runner.lock"
COMPONENTS = (
    "database", "flask", "cpu", "memory",
    "face_verification", "cctv", "chatbot",
    "firebase_sync",
)
VALID_STATUSES = {"healthy", "warning", "critical", "unknown"}
INCIDENT_RETENTION_DAYS = 90
CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60


def configure_logging():
    """Configure monitoring logs."""
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
        force=True
    )


@contextmanager
def single_monitor_instance():
    """Hold an OS-managed Windows byte-range lock for this process lifetime."""
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+b") as lock_handle:
        lock_handle.seek(0)
        try:
            msvcrt.locking(lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            lock_handle.seek(0)
            msvcrt.locking(lock_handle.fileno(), msvcrt.LK_UNLCK, 1)


def validate_report(report):
    """Reject malformed reports before saving any monitoring data."""
    if not isinstance(report, dict):
        raise ValueError("Invalid monitoring report")
    if not isinstance(report.get("checked_at"), str) or not report["checked_at"]:
        raise ValueError("Missing monitoring timestamp")
    if report.get("overall_status") not in VALID_STATUSES:
        raise ValueError("Invalid overall health status")
    for component in COMPONENTS:
        measurement = report.get(component)
        if not isinstance(measurement, dict):
            raise ValueError("Invalid component measurement")
        if measurement.get("status") not in VALID_STATUSES:
            raise ValueError("Invalid component health status")
    if not isinstance(report.get("summary"), str):
        raise ValueError("Invalid monitoring summary")
    if not isinstance(report.get("recommendations"), list):
        raise ValueError("Invalid monitoring recommendations")
    return report


def failed_cycle_report():
    """Represent an unavailable monitoring cycle without fabricating measurements."""
    enabled = os.getenv(
        "FIREBASE_SYNC_ENABLED", ""
    ).lower() == "true"

    demo_only = os.getenv(
        "FIREBASE_DEMO_ONLY", ""
    ).lower() == "true"

    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": "unknown",
        **{
            component: {
                "status": "unknown",
                "message": "Monitoring measurement unavailable.",
            }
            for component in COMPONENTS
        },
        "summary": "Monitoring cycle could not complete.",
        "recommendations": [],
    }

    report["firebase_sync"] = sanitize_firebase_snapshot({
        "status": "unknown",
        "enabled": enabled,
        "demo_only": demo_only,
        "reason": "measurement_failed" if enabled else "disabled",
        "cloud_connectivity": "unverified",
    })

    return report


def monitor_once(app, previous_status=None):
    """Run one health check and update the snapshot and incident history."""
    try:
        with app.app_context():
            report = validate_report(run_monitoring_agent())
            report = dict(report)
            report["firebase_sync"] = sanitize_firebase_snapshot(
                report["firebase_sync"]
            )
    except Exception:
        logging.error("Monitoring cycle failed. Check application configuration securely.")
        report = failed_cycle_report()

    current_status = report["overall_status"]
    safe_report = {
        "checked_at": report["checked_at"],
        "overall_status": current_status,
        "database": report["database"],
        "flask": report["flask"],
        "cpu": report["cpu"],
        "memory": report["memory"],
        "face_verification": report["face_verification"],
        "cctv": report["cctv"],
        "chatbot": report["chatbot"],
        "firebase_sync": report["firebase_sync"],
        "summary": report["summary"],
        "recommendations": report["recommendations"],
    }

    history_updated = True

    try:
        record_incidents(report)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        history_updated = False
        logging.error("Unable to update incident history.")

    try:
        diagnosis = diagnose_system(report)
        diagnosis["available"] = True

        if history_updated:
            history = analyze_incident_history(report)
        else:
            history = {
                "available": False,
                "message": "Incident history update failed.",
            }

        report["intelligence"] = {
            "available": True,
            "diagnosis": diagnosis,
            "history": history,
            "decision": make_decision(diagnosis, history, report),
            "automatic_execution_allowed": False,
        }

    except Exception:
        logging.error("Intelligence analysis failed; monitoring will continue.")

        report["intelligence"] = {
            "available": False,
            "message": "Intelligence analysis is unavailable.",
            "automatic_execution_allowed": False,
        }

    try:
        try:
            with app.app_context():
                recovery = run_recovery_controller(report)

            report["recovery"] = recovery

            if recovery.get("executed"):
                logging.info(
                    "Recovery action: %s | Status: %s",
                    recovery.get("action"),
                    recovery.get("status"),
                )

                if recovery.get("audit_recorded") is False:
                    logging.error("Recovery audit finalization failed.")

        except Exception:
            report["recovery"] = {
                "available": False,
                "executed": False,
                "status": "unavailable",
                "message": "Recovery controller unavailable.",
            }

            logging.error("Recovery controller failed.")

        try:
            report["coordination"] = coordinate_components(report)

        except Exception:
            report["coordination"] = {
                "available": False,
                "message": "Component coordination unavailable.",
            }

            logging.error("Component coordination failed.")

        if os.getenv(
            "MAIN_FIREBASE_SYNC_ENABLED", "false"
        ).lower() == "true":

            from app.services.main_firebase_health import (
                read_main_firebase_health
            )

            from app.tools.health_snapshot import (
                sanitize_main_firebase_snapshot
            )

            main_health = sanitize_main_firebase_snapshot(
                read_main_firebase_health()
            )

            report["main_firebase_sync"] = main_health

            main_status = main_health["status"]
            overall = report["overall_status"]

            if main_status == "critical":
                report["overall_status"] = "critical"

            elif main_status in ("warning", "unknown"):
                if overall == "healthy":
                    report["overall_status"] = "warning"

            if main_status != "healthy":
                report["summary"] = (
                    "Main Firebase: "
                    + main_health["message"]
                    + " | "
                    + report["summary"]
                )
        current_status = report["overall_status"]

        safe_report["overall_status"] = current_status
        safe_report["summary"] = report["summary"]

        if "main_firebase_sync" in report:
            safe_report["main_firebase_sync"] = (
                report["main_firebase_sync"]
            )


        save_health_snapshot(report)
    except (OSError, TypeError, ValueError, KeyError):
        logging.error("Unable to save health snapshot.")

    logging.info("Health report: %s", json.dumps(safe_report))

    if previous_status is not None and current_status != previous_status:
        logging.warning("Health status changed: %s -> %s", previous_status, current_status)

    return current_status


def run_incident_cleanup():
    """Maintain the separate incident database without affecting health checks."""
    try:
        deleted = cleanup_old_incidents(retention_days=INCIDENT_RETENTION_DAYS)
    except (OSError, ValueError, TypeError, sqlite3.Error):
        logging.error("Incident database maintenance failed; monitoring will continue.")
    else:
        logging.info(
            "Incident database maintenance completed: %d old resolved incident(s) deleted.",
            deleted,
        )


def main(argv=None, stop_event=None):
    parser = argparse.ArgumentParser(description="Secure Voting System health monitor")
    parser.add_argument("--once", action="store_true", help="Run a single health check and exit")
    parser.add_argument("--interval", type=int, default=60, help="Seconds between checks (minimum 10)")
    args = parser.parse_args(argv)
    if args.interval < 10:
        parser.error("--interval must be at least 10 seconds")

    if stop_event is None:
        stop_event = threading.Event()

    configure_logging()
    with single_monitor_instance() as acquired:
        if not acquired:
            logging.error("Another monitoring process is already running. Exiting.")
            return 2

        os.environ["FLASK_DEBUG"] = "0"
        try:
            app = create_monitoring_app()
        except Exception:
            logging.error("Monitoring application initialization failed. Check configuration securely.")
            return 1

        logging.info("Operational monitoring started.")

        if args.once:
            status = monitor_once(app)
            logging.info("Monitoring completed.")
            return 0 if status == "healthy" else 1

        previous_status = None
        next_cleanup_at = time.monotonic()
        try:
            while not stop_event.is_set():
                try:
                    previous_status = monitor_once(app, previous_status)
                except Exception:
                    logging.error("Unexpected monitoring loop failure; retrying next cycle.")
                    previous_status = "unknown"

                if time.monotonic() >= next_cleanup_at:
                    run_incident_cleanup()
                    next_cleanup_at = time.monotonic() + CLEANUP_INTERVAL_SECONDS

                stop_event.wait(args.interval)
        except KeyboardInterrupt:
            stop_event.set()
        finally:
            logging.info("Operational monitoring stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
