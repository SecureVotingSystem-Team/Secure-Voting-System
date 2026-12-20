"""Local-only immutable test-election registry and cleanup service."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

DELETE_TABLES = ("voter_participation", "votes", "candidates")
PROTECTED = ("demo_elections", "digital_result_queue", "non_secret_votes",
             "vote_sync_authorizations", "vote_sync_queue")
REQUIRED = {"elections", "election_id_registry", "local_test_election_registry", "ballot_backup_queue",
            "demo_elections", "digital_result_queue", "non_secret_votes", *DELETE_TABLES}
PREFIX = "[LOCAL TEST] "

class CleanupBlocked(Exception):
    pass

def initialize_local_test_registry(engine):
    # Registry survives deletion; IDs can never silently revert to genuine.
    # No existing elections are classified as tests by this migration.
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS local_test_election_registry "
            "(election_id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
        )
        conn.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS local_test_marker_immutable_update "
            "BEFORE UPDATE ON local_test_election_registry BEGIN "
            "SELECT RAISE(ABORT,'LOCAL_TEST_MARKER_IMMUTABLE'); END"
        )
        conn.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS local_test_marker_immutable_delete "
            "BEFORE DELETE ON local_test_election_registry BEGIN "
            "SELECT RAISE(ABORT,'LOCAL_TEST_MARKER_IMMUTABLE'); END"
        )
        conn.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS local_test_marker_immutable_replace "
            "BEFORE INSERT ON local_test_election_registry "
            "WHEN EXISTS (SELECT 1 FROM local_test_election_registry WHERE election_id=NEW.election_id) "
            "BEGIN SELECT RAISE(ABORT,'LOCAL_TEST_MARKER_IMMUTABLE'); END"
        )
        existing = {r[0] for r in conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        for table in ("demo_elections", "digital_result_queue", "non_secret_votes",
                      "vote_sync_authorizations", "vote_sync_queue", "ballot_backup_queue"):
            if table not in existing:
                continue
            # Both insert and update are guarded (including reassignment).
            target = ("(SELECT election_id FROM votes WHERE id=NEW.vote_id)"
                      if table == "ballot_backup_queue" else "NEW.election_id")
            for operation in ("INSERT", "UPDATE"):
                trigger = "local_test_block_" + table + "_" + operation.lower()
                conn.exec_driver_sql(
                    f"CREATE TRIGGER IF NOT EXISTS {trigger} BEFORE {operation} ON {table} "
                    f"WHEN EXISTS (SELECT 1 FROM local_test_election_registry WHERE election_id={target}) "
                    "BEGIN SELECT RAISE(ABORT,'LOCAL_TEST_CLOUD_QUEUE_BLOCKED'); END"
                )

def is_local_test(election_id):
    from flask import current_app
    from app.extensions import db
    from sqlalchemy import text
    # Dedicated cloud-demo database is separate and has no normal test registry.
    if current_app.config.get("VOTE_CLOUD_DEMO_ENABLED", False):
        return False
    return db.session.execute(text(
        "SELECT 1 FROM local_test_election_registry WHERE election_id=:eid"
    ), {"eid": election_id}).scalar() is not None

def mark_new_test(election):
    from app.extensions import db
    from sqlalchemy import text
    if not election.title.startswith(PREFIX):
        raise CleanupBlocked("Invalid test title.")
    db.session.execute(text(
        "INSERT INTO local_test_election_registry(election_id,title) VALUES(:id,:title)"
    ), {"id": election.id, "title": election.title})

def q(name):
    return '"' + name.replace('"', '""') + '"'

def academic_cleanup_enabled():
    flags = (
        "FIREBASE_SYNC_ENABLED", "MAIN_FIREBASE_SYNC_ENABLED",
        "NON_SECRET_FIREBASE_SYNC_ENABLED", "CLOUD_AGGREGATE_REPORTING_ENABLED",
        "CLOUD_AGGREGATE_AUTO_AUTHORIZE", "MAIN_FINAL_TOTALS_ENABLED",
        "BALLOT_BACKUP_QUEUE_ENABLED", "NON_SECRET_WORKER_ENABLED",
        "VOTE_CLOUD_DEMO_ENABLED"
    )
    return (os.getenv("ACADEMIC_LOCAL_CLEANUP_ENABLED", "") == "true"
            and os.getenv("FIREBASE_DEMO_ONLY", "") == "true"
            and all(os.getenv(k, "").lower() == "false" for k in flags))

def normal_academic_cleanup_enabled():
    return os.getenv("ACADEMIC_NORMAL_CLEANUP_ENABLED", "").lower() == "true"

def cleanup(database, ids, execute=False, actor=None):
    from contextlib import ExitStack
    from app.services.election_activity_lock import election_activity, ElectionActivityBusy
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 100
            or any(type(i) is not int or i <= 0 for i in ids)
            or len(set(ids)) != len(ids)):
        raise CleanupBlocked("Invalid selection.")
    if not execute:
        return _cleanup_locked(database, ids, execute, actor)
    try:
        with ExitStack() as stack:
            for eid in sorted(ids):
                stack.enter_context(election_activity(database, eid))
            return _cleanup_locked(database, ids, execute, actor)
    except ElectionActivityBusy as exc:
        raise CleanupBlocked("An election is being synchronized or maintained. Review and retry shortly.") from exc

def _cleanup_locked(database, ids, execute=False, actor=None):
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 100
            or any(type(i) is not int or i <= 0 for i in ids)
            or len(set(ids)) != len(ids)):
        raise CleanupBlocked("Invalid selection.")
    academic = academic_cleanup_enabled() or normal_academic_cleanup_enabled()
    # Explicit cloud authorizations remain protected even in academic mode.
    for key in ("MAIN_AUTHORIZED_ELECTION_IDS", "NON_SECRET_AUTHORIZED_ELECTION_IDS"):
        authorized = {v.strip() for v in os.getenv(key, "").split(",") if v.strip()}
        if any(str(i) in authorized for i in ids):
            raise CleanupBlocked("Selection includes an explicitly cloud-authorized election.")
    database = Path(database).resolve()
    if not database.is_file():
        raise CleanupBlocked("Database not found.")
    marks = ",".join("?" for _ in ids)
    conn = sqlite3.connect(database.as_uri() + ("?mode=rw" if execute else "?mode=ro"),
                           uri=True, timeout=3)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")
        if conn.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise CleanupBlocked("Foreign keys unavailable.")
        conn.execute("BEGIN IMMEDIATE" if execute else "BEGIN")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED.issubset(tables):
            raise CleanupBlocked("Unrecognized database structure.")
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or conn.execute("PRAGMA foreign_key_check").fetchone():
            raise CleanupBlocked("Database integrity checks failed.")
        original_markers = {}
        for eid in ids:
            row = conn.execute("SELECT title,status,privacy_mode,is_archived FROM elections WHERE id=?",(eid,)).fetchone()
            marker = conn.execute("SELECT title FROM local_test_election_registry WHERE election_id=?", (eid,)).fetchone()
            original_markers[eid] = marker
            if (not row or row[1] != "closed" or row[2] != "secret"
                    or row[3] not in (0, 1)
                    or row[0] in ("FICTIONAL CLOUD VOTING DEMO", "SYNTHETIC DEMONSTRATION")):
                raise CleanupBlocked("Closed ordinary secret elections only.")
            if marker and (not marker[0].startswith(PREFIX) or row[0] != marker[0]):
                raise CleanupBlocked("Test classification does not match election.")
            if not academic and (not marker or row[3] != 0):
                raise CleanupBlocked("Unmarked or archived elections require explicit academic cleanup configuration.")
            if not conn.execute("SELECT 1 FROM election_id_registry WHERE election_id=?",(eid,)).fetchone():
                raise CleanupBlocked("Missing election ID registry entry.")
        for table in PROTECTED:
            if table in tables and conn.execute(
                f"SELECT 1 FROM {q(table)} WHERE election_id IN ({marks}) LIMIT 1", ids
            ).fetchone():
                raise CleanupBlocked("Protected dependency: " + table)
        if conn.execute(f"SELECT 1 FROM ballot_backup_queue q JOIN votes v ON v.id=q.vote_id WHERE v.election_id IN ({marks}) LIMIT 1", ids).fetchone():
            raise CleanupBlocked("Protected ballot backup dependency.")
        # Registry must remain untouched, preventing future ID reuse.
        # Refuse unknown schema dependencies instead of guessing deletion order.
        known = REQUIRED | set(PROTECTED)
        for table in tables - known:
            columns = {r[1].lower() for r in conn.execute(f"PRAGMA table_info({q(table)})")}
            refs = conn.execute(f"PRAGMA foreign_key_list({q(table)})").fetchall()
            if columns & {"election_id", "vote_id", "candidate_id"} or any(r[2].lower() in {"elections", "votes", "candidates", "voter_participation"} for r in refs):
                raise CleanupBlocked("Unexpected dependency: " + table)
        counts = {t:conn.execute(f"SELECT COUNT(*) FROM {q(t)} WHERE election_id IN ({marks})",ids).fetchone()[0] for t in DELETE_TABLES}
        counts["elections"] = len(ids)
        cloud_ids = [eid for eid in ids if original_markers[eid] is None]
        if cloud_ids:
            if not normal_academic_cleanup_enabled():
                raise CleanupBlocked("Normal academic cleanup configuration is required for final cloud verification.")
            if len(cloud_ids) > 1:
                raise CleanupBlocked("Select only one cloud-reporting election per deletion.")
            if conn.execute("SELECT 1 FROM elections WHERE status='active' LIMIT 1").fetchone():
                raise CleanupBlocked("Close active elections before performing cloud-verified cleanup.")
        if not execute:
            return counts
        # Keep the SQLite write reservation and per-election lock while comparing the
        # existing aggregate export. The ORM uses a separate read connection and
        # releases its read transaction before local deletion.
        cloud_verification = {
            str(eid): {"mode": "local_test_no_cloud"}
            for eid in ids if original_markers[eid] is not None
        }
        if cloud_ids:
            from app.services.pre_cleanup_final_sync import ensure_final_synced_locked
            for eid in cloud_ids:
                try:
                    proof = ensure_final_synced_locked(database, eid)
                    local_total = conn.execute(
                        "SELECT COUNT(*) FROM votes WHERE election_id=?", (eid,)
                    ).fetchone()[0]
                    if proof.get("verified") is not True or proof.get("total_votes") != local_total:
                        raise CleanupBlocked("Final-result verification did not match local ballot count.")
                    cloud_verification[str(eid)] = proof
                except CleanupBlocked:
                    raise
                except Exception as exc:
                    # Do not expose service-account paths, raw response data or credentials.
                    allowed = {"FINAL_TOTALS_EXPORT_DISABLED", "INSUFFICIENT_BALLOTS",
                               "INSUFFICIENT_BALLOTS_FOR_EXPORT", "INSUFFICIENT_CANDIDATES",
                               "INSUFFICIENT_RESULT_DIVERSITY", "SMALL_CANDIDATE_GROUP",
                               "MAIN_SYNC_DISABLED", "MAIN_SYNC_NOT_AUTHORIZED",
                               "CLOUD_DATA_MISMATCH", "CLOUD_DOCUMENT_MISMATCH",
                               "FIREBASE_HTTP_403", "FIREBASE_HTTP_404",
                               "FINAL_READBACK_MISSING", "Final totals not permitted",
                               "Aggregate reporting disabled", "Election not authorized"}
                    code = str(exc) if str(exc) in allowed else type(exc).__name__
                    raise CleanupBlocked("Firebase final result not verified; local records retained ("+code+").") from exc
        # Backup via a second reader while write lock prevents concurrent writers.
        backup_dir = Path(os.environ["LOCALAPPDATA"]) / "SecureVotingSystem" / "Backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / ("dashboard_cleanup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".db")
        if backup.exists():
            raise CleanupBlocked("Backup filename collision.")
        src = sqlite3.connect(database.as_uri()+"?mode=ro", uri=True, timeout=3)
        try:
            dst = sqlite3.connect(backup)
            try:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise CleanupBlocked("Backup integrity verification failed.")
            finally:
                dst.close()
        finally:
            src.close()
        for table in (*DELETE_TABLES, "elections"):
            before = conn.total_changes
            column = "id" if table == "elections" else "election_id"
            cur = conn.execute(f"DELETE FROM {q(table)} WHERE {column} IN ({marks})",ids)
            if cur.rowcount != counts[table] or conn.total_changes - before != counts[table]:
                raise CleanupBlocked("Unexpected trigger/cascade effects.")
        if conn.execute("PRAGMA foreign_key_check").fetchone() or conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise CleanupBlocked("Post-cleanup integrity checks failed.")
        for eid in ids:
            if not conn.execute("SELECT 1 FROM election_id_registry WHERE election_id=?",(eid,)).fetchone():
                raise CleanupBlocked("Election ID registry changed.")
            if conn.execute("SELECT title FROM local_test_election_registry WHERE election_id=?", (eid,)).fetchone() != original_markers[eid]:
                raise CleanupBlocked("Test classification changed.")
        import json
        conn.execute(
            "CREATE TABLE IF NOT EXISTS local_cleanup_audit "
            "(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, actor TEXT NOT NULL, "
            "selection_json TEXT NOT NULL, counts_json TEXT NOT NULL, backup_name TEXT NOT NULL, "
            "cloud_verification_json TEXT NOT NULL DEFAULT '{}')"
        )
        audit_columns = {r[1] for r in conn.execute("PRAGMA table_info(local_cleanup_audit)")}
        if "cloud_verification_json" not in audit_columns:
            conn.execute("ALTER TABLE local_cleanup_audit ADD COLUMN cloud_verification_json TEXT NOT NULL DEFAULT '{}'")
        conn.execute(
            "INSERT INTO local_cleanup_audit(recorded_at,actor,selection_json,counts_json,backup_name,cloud_verification_json) "
            "VALUES(?,?,?,?,?,?)",
            (datetime.now().astimezone().isoformat(), str(actor or "unknown"),
             json.dumps(ids), json.dumps(counts, sort_keys=True), backup.name,
             json.dumps(cloud_verification, sort_keys=True))
        )
        conn.commit()
        return counts
    except sqlite3.Error:
        raise CleanupBlocked("SQLite rejected cleanup; no changes committed.") from None
    finally:
        if conn.in_transaction:
            conn.rollback()
        conn.close()
