"""Persistent recovery audit and retry protection."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from app.agent.recovery_policy import evaluate_recovery_action
from app.agent.recovery_guard import (
    COOLDOWN_SECONDS,
    MAX_ATTEMPTS,
    WINDOW_SECONDS,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RECOVERY_DB = PROJECT_ROOT / "monitor_logs" / "recovery.sqlite3"


def connect():
    RECOVERY_DB.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        RECOVERY_DB, timeout=5
    )

    connection.row_factory = sqlite3.Row
    return connection


def initialize_recovery_store():
    with closing(connect()) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS recovery_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    attempted_at REAL NOT NULL,
                    completed_at REAL,
                    status TEXT NOT NULL,
                    message TEXT
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS recovery_action_time
                ON recovery_attempts(action, attempted_at)
            """)


def reserve_recovery_attempt(action):
    if not isinstance(action, str):
        return {
            "allowed": False,
            "reason": "invalid_action",
        }

    policy = evaluate_recovery_action(action)

    if not policy["automatic_execution_allowed"]:
        return {
            "allowed": False,
            "reason": "policy_restriction",
        }

    initialize_recovery_store()

    with closing(connect()) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")

            now = time.time()

            rows = connection.execute("""
                SELECT attempted_at
                FROM recovery_attempts
                WHERE action = ?
                  AND attempted_at > ?
                ORDER BY attempted_at
            """, (
                action,
                now - WINDOW_SECONDS,
            )).fetchall()

            if len(rows) >= MAX_ATTEMPTS:
                return {
                    "allowed": False,
                    "reason": "retry_limit_reached",
                }

            if rows:
                elapsed = now - rows[-1]["attempted_at"]

                if elapsed < COOLDOWN_SECONDS:
                    return {
                        "allowed": False,
                        "reason": "cooldown_active",
                    }

            cursor = connection.execute("""
                INSERT INTO recovery_attempts (
                    action, attempted_at, status
                )
                VALUES (?, ?, 'reserved')
            """, (action, now))

            return {
                "allowed": True,
                "attempt_id": cursor.lastrowid,
                "reason": "attempt_reserved",
            }


def complete_recovery_attempt(attempt_id, result):
    status = result.get("status", "failed")

    if status not in ("completed", "failed", "blocked"):
        status = "failed"

    with closing(connect()) as connection:
        with connection:
            connection.execute("""
                UPDATE recovery_attempts
                SET completed_at = ?,
                    status = ?,
                    message = ?
                WHERE id = ?
                  AND status = 'reserved'
            """, (
                time.time(),
                status,
                str(result.get("message", ""))[:200],
                attempt_id,
            ))


def get_recovery_history(limit=30):
    initialize_recovery_store()

    limit = max(1, min(int(limit), 50))

    with closing(connect()) as connection:
        rows = connection.execute("""
            SELECT *
            FROM recovery_attempts
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return {
        "available": True,
        "attempts": [dict(row) for row in rows],
    }
