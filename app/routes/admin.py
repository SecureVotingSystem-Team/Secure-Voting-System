
from app.models import VoteSyncAuthorization

from app.services.vote_sync_security import (
    vote_cloud_demo_enabled,
    require_vote_cloud_demo_environment,
    FICTIONAL_ELECTION_TITLE
)

from app.services.vote_sync_service import (
    FICTIONAL_CANDIDATES
)

from app.services.vote_sync_authorization_service import (
    authorize_fictional_election
)

from app.services.demo_election_service import is_registered_demo
from flask import jsonify, session
from app.tools.health_snapshot import load_health_snapshot
from app.agent.central_agent import ask_admin_agent
from app.tools.incident_store import get_incident_history
import secrets
import hmac
import sqlite3
import os
from flask import current_app
from datetime import datetime
from app.security.encryption import decrypt_vote_choice
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)
from flask_login import (
    login_required,
    current_user
)
from app.extensions import db
from app.security.encryption import decrypt_vote_choice
from app.models import (
    Election,
    Candidate,
    Vote,
    VoterParticipation,
    User,
    WebAuthnCredential,
    FaceCredential
)
admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/admin"
)


# ============================================================
# ADMIN CHECK
# ============================================================

def admin_required():

    if not current_user.is_authenticated:
        return False

    return current_user.role == "admin"


# ============================================================
# ADMIN DASHBOARD
# ============================================================

@admin_bp.route("/dashboard")
@login_required
def dashboard():

    if not admin_required():
        return "Access denied. Admins only.", 403

    # --------------------------------------------------
    # LOAD ELECTIONS AND RESULTS (existing functionality)
    # --------------------------------------------------

    elections = Election.query.order_by(
        Election.id.desc()
    ).all()

    election_data = []

    for election in elections:
        results = []

        votes = Vote.query.filter_by(
            election_id=election.id
        ).all()

        vote_counts = {
            candidate.id: 0
            for candidate in election.candidates
        }

        for vote in votes:
            try:
                candidate_id = decrypt_vote_choice(
                    vote.encrypted_candidate
                )

                if candidate_id in vote_counts:
                    vote_counts[candidate_id] += 1

            except Exception as error:
                print("Vote decryption error:", error)

        for candidate in election.candidates:
            results.append({
                "candidate": candidate,
                "votes": vote_counts.get(candidate.id, 0)
            })

        election_data.append({
            "election": election,
            "total_votes": len(votes),
            "results": results
        })

    # --------------------------------------------------
    # LOAD SAVED CCTV VIOLATION IMAGES
    # --------------------------------------------------

    snapshot_folder = os.path.join(
        current_app.root_path,
        "static",
        "cctv_violations"
    )

    os.makedirs(snapshot_folder, exist_ok=True)

    violation_images = []

    for filename in os.listdir(snapshot_folder):
        if filename.lower().endswith((".jpg", ".jpeg", ".png")):
            image_path = os.path.join(snapshot_folder, filename)

            if os.path.isfile(image_path):
                violation_images.append({
                    "filename": filename,
                    "timestamp": datetime.fromtimestamp(
                        os.path.getmtime(image_path)
                    ).strftime("%Y-%m-%d %H:%M:%S")
                })

    violation_images.sort(
        key=lambda image: image["timestamp"],
        reverse=True
    )

    snapshot_folder = os.path.join(
        current_app.root_path,
        "static",
        "cctv_violations"
    )
    os.makedirs(snapshot_folder, exist_ok=True)

    violation_images = []

    for filename in os.listdir(snapshot_folder):
        if filename.lower().endswith((".jpg", ".jpeg", ".png")):
            image_path = os.path.join(snapshot_folder, filename)

            if os.path.isfile(image_path):
                violation_images.append({
                    "filename": filename,
                    "timestamp": datetime.fromtimestamp(
                        os.path.getmtime(image_path)
                    ).strftime("%Y-%m-%d %H:%M:%S")
                })

    violation_images.sort(
        key=lambda image: image["timestamp"],
        reverse=True
    )

    # --------------------------------------------------
    # DISPLAY DASHBOARD WITH VIOLATION IMAGES
    # --------------------------------------------------
    session.setdefault(
       "admin_ai_csrf",
        secrets.token_urlsafe(32)
    )


    main_sync_stats = None

    if not vote_cloud_demo_enabled():

        authorized_ids = current_app.config.get(
            "MAIN_AUTHORIZED_ELECTION_IDS", ()
        )

        worker_status = current_app.extensions.get(
            "main_firebase_status", {}
        )

        from app.models import BallotBackupQueue

        receipt_counts = dict(
            db.session.query(
                BallotBackupQueue.status,
                db.func.count(BallotBackupQueue.id)
            )
            .join(Vote, BallotBackupQueue.vote_id == Vote.id)
            .filter(
                Vote.election_id.in_(authorized_ids),
                Vote.election_id != 1
            )
            .group_by(BallotBackupQueue.status)
            .all()
        )

        main_sync_stats = {
            "receipt_pending": receipt_counts.get("pending", 0),
            "receipt_synced": receipt_counts.get("synced", 0),
            "receipt_failed": receipt_counts.get("failed", 0),
            "receipt_total": sum(receipt_counts.values()),

            "synced": worker_status.get("synced"),
            "pending": worker_status.get("pending"),
            "blocked": worker_status.get("blocked"),
            "retry_attempts": worker_status.get("retry_attempts"),
            "retrying": worker_status.get("retrying", False),
            "last_success": worker_status.get("last_success"),
            "worker_running": worker_status.get("worker_running"),

            "enabled": (
                current_app.config.get(
                    "MAIN_FIREBASE_SYNC_ENABLED", False
                )
                and current_app.config.get(
                    "MAIN_FINAL_TOTALS_ENABLED", False
                )
            ),
            "authorized": len(authorized_ids),
            "total_votes": Vote.query.count(),
            "closed": Election.query.filter(
                Election.id.in_(authorized_ids),
                Election.status == "closed"
            ).count()
        }


    evm_sync_stats = None

    if vote_cloud_demo_enabled():

        require_vote_cloud_demo_environment()

        from app.models import VoteSyncQueue

        election = Election.query.filter_by(
            title=FICTIONAL_ELECTION_TITLE
        ).one_or_none()

        if election is not None:

            total = Vote.query.filter_by(
                election_id=election.id
            ).count()

            queue = VoteSyncQueue.query.filter_by(
                election_id=election.id
            )

            synced = queue.filter_by(status="synced").count()
            pending = queue.filter_by(status="pending").count()
            failed = queue.filter_by(status="failed").count()

            evm_sync_stats = {
                "total": total,
                "synced": synced,
                "pending": pending,
                "failed": failed,
                "percentage": round(
                    synced * 100 / total, 1
                ) if total else 0,
                "election_status": election.status,
                "minimum_ballots_met": total >= 10
            }

    return render_template(
        "admin/dashboard.html",
        election_data=election_data,
        violation_images=violation_images,
        evm_sync_stats=evm_sync_stats,
        main_sync_stats=main_sync_stats
    )
# ============================================================
# ADMIN AI ASSISTANT
# ============================================================

from app.agent.llm_handler import AIServiceUnavailable
from app.tools.component_health import record_component_health

@admin_bp.route("/ai-chat", methods=["POST"])
@login_required
def admin_ai_chat():

    if not admin_required():
        return jsonify({
            "success": False,
            "error": "Admin access required."
        }), 403

    # Validate session-based CSRF token
    submitted_token = request.headers.get("X-CSRF-Token", "")
    session_token = session.get("admin_ai_csrf")

    if (
        not submitted_token
        or not session_token
        or not hmac.compare_digest(
            submitted_token,
            session_token
        )
    ):
        return jsonify({
            "success": False,
            "error": "Invalid security token. Refresh the page."
        }), 403

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "A valid JSON object is required."
        }), 400

    question = data.get("question", "")

    if not isinstance(question, str) or not question.strip():
        return jsonify({
            "success": False,
            "error": "Please enter a question."
        }), 400

    if len(question) > 1000:
        return jsonify({
            "success": False,
            "error": "Question must be under 1000 characters."
        }), 400

    try:
        answer = ask_admin_agent(question)
        record_component_health("chatbot", "healthy")

        return jsonify({
            "success": True,
            "answer": answer
        })

    except AIServiceUnavailable:
        record_component_health("chatbot", "warning")
        current_app.logger.warning(
            "Admin AI assistant service unavailable."
        )

        return jsonify({
            "success": False,
            "error": (
                "AI assistant is temporarily unavailable. "
                "Please try again later."
            )
        }), 503

    except Exception as exc:
        record_component_health("chatbot", "critical")
        current_app.logger.error(
            "Unexpected admin AI assistant failure: error_type=%s",
            type(exc).__name__,
        )

        return jsonify({
            "success": False,
            "error": "An internal AI assistant error occurred."
        }), 500

# ============================================================
# ADD ELECTION
# ============================================================

@admin_bp.route(
    "/election/create",
    methods=["POST"]
)
@login_required
def create_election():

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )

    title = request.form.get(
        "title",
        ""
    ).strip()

    description = request.form.get(
        "description",
        ""
    ).strip()

    start_date_text = request.form.get(
        "start_date",
        ""
    )

    end_date_text = request.form.get(
        "end_date",
        ""
    )

    status = request.form.get(
        "status",
        "draft"
    )


    if not title:

        flash(
            "Election title is required."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    if not start_date_text or not end_date_text:

        flash(
            "Start date and end date are required."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    try:

        start_date = datetime.fromisoformat(
            start_date_text
        )

        end_date = datetime.fromisoformat(
            end_date_text
        )

    except ValueError:

        flash(
            "Invalid date or time."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    if end_date <= start_date:

        flash(
            "End date must be after start date."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    if status not in [
        "draft",
        "active",
        "closed"
    ]:

        status = "draft"


    if title == FICTIONAL_ELECTION_TITLE:

        try:
            require_vote_cloud_demo_environment()
        except Exception:
            db.session.rollback()
            return "Demonstration environment required.", 403

        if status != "draft":
            return "Fictional elections must start in draft.", 403

    elif vote_cloud_demo_enabled():
        return "Only fictional elections are allowed.", 403


    from app.services.election_scheduler import scheduled_status

    if title != FICTIONAL_ELECTION_TITLE and not vote_cloud_demo_enabled():

        if start_date.tzinfo is not None or end_date.tzinfo is not None:
            return "Use local date and time.", 400

        status = scheduled_status(start_date, end_date)

    from app.services.local_test_election_cleanup import PREFIX, mark_new_test
    local_test = request.form.get("local_test") == "yes"
    if local_test:
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return "Local test creation requires localhost.", 403
        if vote_cloud_demo_enabled() or title == FICTIONAL_ELECTION_TITLE:
            return "Local tests cannot use a cloud demo.", 403
        title = PREFIX + title
        if len(title) > 200:
            return "Test election title is too long.", 400
    elif title.startswith(PREFIX):
        return "Reserved test-election prefix.", 400

    privacy_mode = "secret"

    if privacy_mode not in ("secret", "non_secret"):
        return "Invalid voting privacy mode.", 400

    if privacy_mode == "non_secret":

        if status != "draft":
            return "Non-secret elections must begin as drafts.", 400

        if request.form.get("non_secret_confirmation") != "yes":
            return "Non-secret voting confirmation required.", 400

        if title == FICTIONAL_ELECTION_TITLE:
            return "Reserved election title.", 400

        from app.services.non_secret_admin_authorization import (
            require_non_secret_draft_creation
        )

        try:
            require_non_secret_draft_creation()

        except PermissionError:
            db.session.rollback()
            return "Non-secret draft creation is not authorized.", 403

        except Exception:
            db.session.rollback()
            return "Required voting environment is unavailable.", 403

    if local_test:
        description = (description or "") + "\n\nFictional local test only. Cloud export prohibited."
    else:
        description = (description or '') + '\n\n' + 'Final aggregate disclosure policy: After election closure, exact candidate-wise vote totals may be stored in Firebase regardless of turnout. Individual ballots remain confidential.'

    election = Election(
        id=db.session.execute(__import__("sqlalchemy").text("SELECT COALESCE(MAX(election_id), 0) + 1 FROM election_id_registry")).scalar_one(),
        privacy_mode=privacy_mode,

        title=title,

        description=description,

        start_date=start_date,

        end_date=end_date,

        status=status

    )


    db.session.add(
        election
    )

    if local_test:
        try:
            db.session.flush()
            mark_new_test(election)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Local test election creation failed")
            return "Local test election creation failed.", 500
    else:
        db.session.commit()


    flash(
        "Election added successfully."
    )

    return redirect(
        url_for("admin.dashboard")
    )


# ============================================================
# REMOVE ELECTION
# ============================================================

@admin_bp.route(
    "/election/<int:election_id>/remove",
    methods=["POST"]
)
@login_required
def remove_election(election_id):

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )


    election = Election.query.get_or_404(
        election_id
    )


    if election.is_archived:
        flash("Restore this election before modifying it.")
        return redirect(url_for("admin.dashboard"))

    if is_registered_demo(election.id):
        return "Synthetic elections are protected.", 403

    if (
        election.privacy_mode == "non_secret"
        and election.status != "draft"
    ):
        return "Active or closed non-secret elections cannot be removed.", 403

    if election.title == FICTIONAL_ELECTION_TITLE:

        try:
            require_vote_cloud_demo_environment()
        except Exception:
            db.session.rollback()
            return "Demonstration environment required.", 403

        authorization = VoteSyncAuthorization.query.filter_by(
            election_id=election.id
        ).one_or_none()

        if authorization is not None:
            return "Authorized fictional election is protected.", 403

    elif vote_cloud_demo_enabled():
        return "Only fictional elections are allowed.", 403



    # --------------------------------------------------------
    # Do not delete an election after votes exist.
    # --------------------------------------------------------

    vote_count = Vote.query.filter_by(
        election_id=election.id
    ).count()


    participation_count = (
        VoterParticipation.query
        .filter_by(
            election_id=election.id
        )
        .count()
    )


    if vote_count > 0 or participation_count > 0:

        flash(
            "This election cannot be removed because "
            "votes or voter participation have already "
            "been recorded."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    # --------------------------------------------------------
    # Remove candidates first.
    # --------------------------------------------------------

    Candidate.query.filter_by(
        election_id=election.id
    ).delete(
        synchronize_session=False
    )


    db.session.delete(
        election
    )

    db.session.commit()


    flash(
        "Election removed successfully."
    )

    return redirect(
        url_for("admin.dashboard")
    )


# ============================================================
# CHANGE ELECTION STATUS
# ============================================================

@admin_bp.route(
    "/election/<int:election_id>/status",
    methods=["POST"]
)
@login_required
def change_election_status(election_id):

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )


    election = Election.query.get_or_404(
        election_id
    )


    if election.is_archived:
        flash("Restore this election before modifying it.")
        return redirect(url_for("admin.dashboard"))

    if is_registered_demo(election.id):
        return "Synthetic elections are protected.", 403



    status = request.form.get(
        "status"
    )


    if status not in [
        "draft",
        "active",
        "closed"
    ]:

        flash(
            "Invalid election status."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    if election.title == FICTIONAL_ELECTION_TITLE:

        try:
            require_vote_cloud_demo_environment()
        except Exception:
            db.session.rollback()
            return "Demonstration environment required.", 403

        authorization = VoteSyncAuthorization.query.filter_by(
            election_id=election.id
        ).one_or_none()

        if status == "active":

            if authorization is None:
                return "Fictional authorization required.", 403

            if not authorization.export_enabled:
                return "Cloud authorization disabled.", 403

            candidates = Candidate.query.filter_by(
                election_id=election.id
            ).all()

            if (
                len(candidates) != 3
                or {c.name for c in candidates}
                != FICTIONAL_CANDIDATES
            ):
                return "Invalid fictional candidates.", 403

        if authorization is not None and status == "draft":
            return "Authorized election cannot return to draft.", 403

        if election.status == "closed" and status != "closed":
            return "Closed fictional election cannot reopen.", 403

    elif vote_cloud_demo_enabled():
        return "Only fictional elections are allowed.", 403

    if election.privacy_mode == "non_secret":

        allowed_transitions = {
            "draft": {"draft", "active"},
            "active": {"active", "closed"},
            "closed": {"closed"}
        }

        if status not in allowed_transitions.get(
            election.status, set()
        ):
            return "Invalid non-secret election transition.", 403

        if status == election.status:
            return redirect(url_for("admin.dashboard"))

        if status == "active":

            from app.services.non_secret_admin_authorization import (
                require_non_secret_activation
            )

            try:

                candidates = Candidate.query.filter_by(
                    election_id=election.id
                ).all()

                require_non_secret_activation(
                    election,
                    candidates
                )

            except PermissionError:

                db.session.rollback()

                return (
                    "Non-secret election activation is not authorized.",
                    403
                )

            except ValueError:

                db.session.rollback()

                return (
                    "Election dates or candidate configuration are invalid.",
                    400
                )

            except Exception:

                db.session.rollback()

                return (
                    "Election activation validation failed.",
                    403
                )

    if (
        election.privacy_mode == "secret"
        and election.title != FICTIONAL_ELECTION_TITLE
        and not vote_cloud_demo_enabled()
    ):
        from app.services.election_scheduler import scheduled_status

        expected_status = scheduled_status(
            election.start_date,
            election.end_date
        )

        if election.status == "closed":
            expected_status = "closed"

        if status != expected_status:
            flash("Election status is automatically controlled by its schedule.")
            return redirect(url_for("admin.dashboard"))

    election.status = status

    db.session.commit()


    flash(
        f"Election status changed to {status}."
    )


    return redirect(
        url_for("admin.dashboard")
    )


# ============================================================
# ADD CANDIDATE
# ============================================================

@admin_bp.route(
    "/election/<int:election_id>/candidate/add",
    methods=["POST"]
)
@login_required
def add_candidate(election_id):

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )


    election = Election.query.get_or_404(
        election_id
    )


    if election.is_archived:
        flash("Restore this election before modifying it.")
        return redirect(url_for("admin.dashboard"))

    if is_registered_demo(election.id):
        return "Synthetic elections are protected.", 403



    if (
        election.privacy_mode == "non_secret"
        and election.status != "draft"
    ):
        return "Candidates can only be added in draft elections.", 403

    name = request.form.get(
        "name",
        ""
    ).strip()


    if not name:

        flash(
            "Candidate name is required."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    # --------------------------------------------------------
    # Prevent duplicate candidate names
    # in the same election.
    # --------------------------------------------------------

    existing = Candidate.query.filter_by(
        election_id=election.id,
        name=name
    ).first()


    if existing:

        flash(
            "This candidate already exists "
            "in this election."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    if election.title == FICTIONAL_ELECTION_TITLE:

        try:
            require_vote_cloud_demo_environment()
        except Exception:
            db.session.rollback()
            return "Demonstration environment required.", 403

        if election.status != "draft":
            return "Fictional election must be in draft.", 403

        if name not in FICTIONAL_CANDIDATES:
            return "Only reserved fictional candidates are allowed.", 403

        authorization = VoteSyncAuthorization.query.filter_by(
            election_id=election.id
        ).one_or_none()

        if authorization is not None:
            return "Authorized candidates cannot be changed.", 403

    elif vote_cloud_demo_enabled():
        return "Only fictional elections are allowed.", 403

    candidate = Candidate(

        name=name,

        election_id=election.id

    )


    db.session.add(
        candidate
    )

    db.session.commit()


    flash(
        f"Candidate '{name}' added successfully."
    )


    return redirect(
        url_for("admin.dashboard")
    )


# ============================================================
# REMOVE CANDIDATE
# ============================================================

@admin_bp.route(
    "/candidate/<int:candidate_id>/remove",
    methods=["POST"]
)
@login_required
def remove_candidate(candidate_id):

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )


    candidate = Candidate.query.get_or_404(
        candidate_id
    )

    if is_registered_demo(candidate.election_id):
        return "Synthetic elections are protected.", 403

    election = db.session.get(
        Election,
        candidate.election_id
    )

    if election is None:
        return "Election not found.", 404

    if (
        election.privacy_mode == "non_secret"
        and election.status != "draft"
    ):
        return "Candidates can only be removed in draft elections.", 403

    if election.title == FICTIONAL_ELECTION_TITLE:

        try:
            require_vote_cloud_demo_environment()
        except Exception:
            db.session.rollback()
            return "Demonstration environment required.", 403

        if election.status != "draft":
            return "Fictional candidates are protected.", 403

        authorization = VoteSyncAuthorization.query.filter_by(
            election_id=election.id
        ).one_or_none()

        if authorization is not None:
            return "Authorized fictional candidates are protected.", 403

    elif vote_cloud_demo_enabled():
        return "Only fictional elections are allowed.", 403



    # --------------------------------------------------------
    # Never remove a candidate after receiving votes.
    # --------------------------------------------------------

    vote_count = Vote.query.filter_by(
        election_id=candidate.election_id
    ).count()


    if vote_count > 0:

        flash(
            "This candidate cannot be removed because "
            "votes have already been recorded."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    candidate_name = candidate.name


    db.session.delete(
        candidate
    )

    db.session.commit()


    flash(
        f"Candidate '{candidate_name}' removed."
    )


    return redirect(
        url_for("admin.dashboard")
    )

# ============================================================
# RESET VOTER TEST DATA
# ============================================================

@admin_bp.route(
    "/reset-voter-data",
    methods=["POST"]
)
@login_required
def reset_voter_data():

    # --------------------------------------------------------
    # ADMIN ONLY
    # --------------------------------------------------------

    if not admin_required():

        return (
            "Access denied. Admins only.",
            403
        )


    # --------------------------------------------------------
    # EXTRA CONFIRMATION
    # --------------------------------------------------------

    confirmation = request.form.get(
        "confirmation",
        ""
    ).strip()

    if confirmation != "RESET":

        flash(
            "Reset cancelled. You must type RESET exactly."
        )

        return redirect(
            url_for("admin.dashboard")
        )


    protected_election = Election.query.filter(
        Election.privacy_mode == "non_secret",
        Election.status != "draft"
    ).first()

    if protected_election is not None:

        db.session.rollback()

        return (
            "Voter data reset is prohibited while protected "
            "non-secret elections exist.",
            403
        )

    try:

        # ----------------------------------------------------
        # 1. DELETE ALL VOTES
        # ----------------------------------------------------

        Vote.query.delete(
            synchronize_session=False
        )


        # ----------------------------------------------------
        # 2. DELETE VOTER PARTICIPATION RECORDS
        # ----------------------------------------------------

        VoterParticipation.query.delete(
            synchronize_session=False
        )


        # ----------------------------------------------------
        # 3. DELETE ALL WEBAUTHN / PASSKEY CREDENTIALS
        # ----------------------------------------------------

        WebAuthnCredential.query.delete(
            synchronize_session=False
        )
        FaceCredential.query.delete(
            synchronize_session=False
        )


        # ----------------------------------------------------
        # 4. DELETE ONLY VOTER ACCOUNTS
        #
        # ADMIN ACCOUNTS ARE KEPT
        # ----------------------------------------------------

        User.query.filter_by(
            role="voter"
        ).delete(
            synchronize_session=False
        )


        # ----------------------------------------------------
        # 5. SAVE CHANGES
        # ----------------------------------------------------

        db.session.commit()


        flash(
            "All voter test data has been reset successfully. "
            "Admins, elections and candidates were kept."
        )


    except Exception as error:

        db.session.rollback()

        print(
            "Voter data reset error:",
            error
        )

        flash(
            "Reset failed. No changes were committed."
        )


    return redirect(
        url_for("admin.dashboard")
    )

# ============================================================
# PHASE 3: READ-ONLY ADMIN HEALTH API
# ============================================================

@admin_bp.route(
    "/api/system-health",
    methods=["GET"],
)
@login_required
def admin_system_health():

    if not admin_required():
        return jsonify({
            "error": "Access denied."
        }), 403

    report = load_health_snapshot()

    response = jsonify(report)

    # Never cache operational health responses.
    response.headers["Cache-Control"] = (
        "no-store, private"
    )

    return response, 200

# ============================================================
# PHASE 4: ADMIN INCIDENT HISTORY API
# ============================================================

@admin_bp.route(
    "/api/incidents",
    methods=["GET"],
)
@login_required
def admin_incident_history():

    if not admin_required():
        return jsonify({
            "error": "Access denied."
        }), 403

    try:
        report = get_incident_history(limit=30)

    except (OSError, ValueError, sqlite3.Error):
        report = {
            "available": False,
            "active_count": None,
            "incidents": [],
            "message": "Incident history is unavailable.",
        }

    response = jsonify(report)

    response.headers["Cache-Control"] = (
        "no-store, private"
    )

    return response, 200



@admin_bp.route(
    "/election/<int:election_id>/authorize-cloud-demo",
    methods=["POST"]
)
@login_required
def authorize_cloud_demo(election_id):

    if not admin_required():
        return "Access denied. Admins only.", 403

    confirmation = (
        request.form.get("fictional_confirmation") == "yes"
    )

    try:

        authorize_fictional_election(
            election_id,
            confirmation
        )

        db.session.commit()

    except (PermissionError, ValueError):

        db.session.rollback()

        return "Fictional authorization rejected.", 403

    except Exception:

        db.session.rollback()

        return "Fictional authorization failed.", 500

    flash("Fictional election authorized successfully.")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/fictional-demo", methods=["GET", "POST"])
@login_required
def fictional_demo():

    from flask import abort, make_response
    from flask_login import login_fresh
    from app.services.synthetic_outbox_service import (
        require_synthetic_outbox_environment
    )
    from app.services.vote_sync_payload import (
        validate_fictional_identity,
        validate_fictional_dataset
    )
    from app.services.simulated_transaction import (
        save_simulated_transaction
    )
    from app.models import SyntheticResultOutbox

    if not admin_required() or not login_fresh():
        abort(403)

    try:
        require_synthetic_outbox_environment()
        validate_fictional_identity(current_user)
        validate_fictional_dataset(1)
    except Exception:
        abort(403)

    candidates = [
        "Fictional Candidate A",
        "Fictional Candidate B",
        "Fictional Candidate C"
    ]

    serial = None

    if request.method == "POST":

        candidate_name = request.form.get("candidate_name")

        if candidate_name not in candidates:
            abort(400)

        serial = save_simulated_transaction(
            election_id=1,
            candidate_name=candidate_name
        )

    counts = {}

    for name in candidates:

        counts[name] = SyntheticResultOutbox.query.filter_by(
            candidate_name=name,
            status="synced"
        ).count()

    response = make_response(render_template(
        "admin/fictional_demo.html",
        candidates=candidates,
        serial=serial,
        counts=counts
    ))

    response.headers["Cache-Control"] = "no-store"

    return response


@admin_bp.route("/fictional-demo/verify-cloud", methods=["POST"])
@login_required
def verify_fictional_cloud():

    from flask import abort, jsonify
    from flask_login import login_fresh

    from app.services.demo_cloud_totals import (
        verify_demo_cloud_totals
    )

    if not admin_required() or not login_fresh():
        abort(403)

    try:
        result = verify_demo_cloud_totals()

    except PermissionError:
        abort(403)

    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"

    return response


# ============================================================
# ADMINISTRATOR-ONLY SYNTHETIC EVM DEMONSTRATION
# ============================================================

@admin_bp.route("/synthetic-evm", methods=["GET"])
@login_required
def synthetic_evm():

    from flask import abort, make_response
    from flask_login import login_fresh
    from types import SimpleNamespace
    from app.services.synthetic_outbox_service import (
        require_synthetic_outbox_environment
    )
    from app.services.vote_sync_payload import (
        validate_fictional_identity,
        validate_fictional_dataset
    )

    if not admin_required() or not login_fresh():
        abort(403)

    try:
        require_synthetic_outbox_environment()
        validate_fictional_identity(current_user)
        validate_fictional_dataset(1)
    except Exception:
        abort(403)

    election = SimpleNamespace(
        id=1,
        title="SYNTHETIC EVM DEMONSTRATION",
        candidates=[
            SimpleNamespace(id=1, name="Fictional Candidate A"),
            SimpleNamespace(id=2, name="Fictional Candidate B"),
            SimpleNamespace(id=3, name="Fictional Candidate C")
        ]
    )

    response = make_response(render_template(
        "virtual_evm.html",
        election=election,
        synthetic_evm_mode=True
    ))

    response.headers["Cache-Control"] = "no-store"

    return response


@admin_bp.route("/synthetic-evm/cast", methods=["POST"])
@login_required
def synthetic_evm_cast():

    from flask import abort, jsonify, session
    from flask_login import login_fresh
    from app.services.simulated_transaction import (
        save_simulated_transaction
    )
    import secrets

    if not admin_required() or not login_fresh():
        abort(403)

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400)

    if str(data.get("candidate_id")) not in {"1", "2", "3"}:
        abort(400)

    # Administrator-selected synthetic test data only.
    # This route does not access authenticated voter ballots.
    candidate_name = {
        "1": "Fictional Candidate A",
        "2": "Fictional Candidate B",
        "3": "Fictional Candidate C"
    }[str(data["candidate_id"])]

    try:
        serial = save_simulated_transaction(
            election_id=1,
            candidate_name=candidate_name
        )
    except PermissionError:
        abort(403)

    session["last_synthetic_evm_serial"] = serial

    return jsonify({
        "success": True,
        "serial_number": serial,
        "redirect": url_for("admin.synthetic_evm_recorded")
    })


@admin_bp.route("/synthetic-evm/recorded", methods=["GET"])
@login_required
def synthetic_evm_recorded():

    from flask import abort, session, make_response
    from flask_login import login_fresh
    from types import SimpleNamespace
    from app.services.synthetic_outbox_service import (
        require_synthetic_outbox_environment
    )
    from app.services.vote_sync_payload import (
        validate_fictional_identity,
        validate_fictional_dataset
    )

    if not admin_required() or not login_fresh():
        abort(403)

    try:
        require_synthetic_outbox_environment()
        validate_fictional_identity(current_user)
        validate_fictional_dataset(1)
    except Exception:
        abort(403)

    serial = session.pop("last_synthetic_evm_serial", None)

    if not serial:
        abort(404)

    response = make_response(render_template(
        "vote_recorded.html",
        election=SimpleNamespace(
            id=1,
            title="SYNTHETIC DEMONSTRATION - NOT A REAL VOTE"
        ),
        serial_number=serial,
        synthetic_evm_mode=True
    ))

    response.headers["Cache-Control"] = "no-store"

    return response


@admin_bp.route('/cloud-dashboard')
@login_required
def cloud_dashboard():
    if not admin_required():
        return 'Access denied. Admins only.', 403
    from app.services.cloud_admin_dashboard import dashboard_snapshot, read_cloud_results
    from flask import make_response
    elections = Election.query.order_by(Election.id.desc()).all()
    selected = request.args.get('election_id', type=int)
    election = next((e for e in elections if e.id == selected), None) if selected is not None else next(iter(elections), None)
    if selected is not None and election is None:
        return 'Election not found', 404
    metrics = dashboard_snapshot(election) if election else None
    status, results = read_cloud_results(election) if election else ('No election', [])
    response = make_response(render_template('admin/cloud_dashboard.html', elections=elections, election=election, metrics=metrics, status=status, results=results))
    response.headers['Cache-Control'] = 'no-store, private'
    return response


@admin_bp.context_processor
def current_aggregate_overview():
    if request.endpoint != "admin.dashboard":
        return {}

    if not admin_required():
        return {}

    from app.services.cloud_aggregate_reporting import (
        aggregate_overview
    )

    return {"aggregate_stats": aggregate_overview()}



# ============================================================
# ARCHIVE AND RESTORE ELECTIONS
# ============================================================

@admin_bp.route(
    "/election/<int:election_id>/archive",
    methods=["POST"]
)
@login_required
def archive_election(election_id):

    if not admin_required():
        return "Access denied. Admins only.", 403

    election = Election.query.get_or_404(election_id)

    if (
        is_registered_demo(election.id)
        or election.title == FICTIONAL_ELECTION_TITLE
        or vote_cloud_demo_enabled()
        or election.privacy_mode != "secret"
    ):
        return "Protected election.", 403

    if election.status != "closed":
        flash("Only closed elections can be archived.")
        return redirect(url_for("admin.dashboard"))

    election.is_archived = True

    db.session.commit()

    flash("Election archived successfully.")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route(
    "/election/<int:election_id>/restore",
    methods=["POST"]
)
@login_required
def restore_election(election_id):

    if not admin_required():
        return "Access denied. Admins only.", 403

    election = Election.query.get_or_404(election_id)

    if (
        is_registered_demo(election.id)
        or election.title == FICTIONAL_ELECTION_TITLE
        or vote_cloud_demo_enabled()
        or election.privacy_mode != "secret"
    ):
        return "Protected election.", 403

    if election.status != "closed":
        return "Only closed elections can be restored.", 403

    election.is_archived = False

    db.session.commit()

    flash("Election restored successfully.")

    return redirect(url_for("admin.dashboard"))




@admin_bp.route("/election-cleanup/review", methods=["POST"])
@login_required
def review_election_cleanup():
    from flask import request, jsonify
    from sqlalchemy import text

    if not admin_required():
        return jsonify(error="Access denied"), 403

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify(error="Invalid request"), 400

    ids = payload.get("election_ids")

    if (
        not isinstance(ids, list)
        or not ids
        or len(ids) > 100
        or any(type(i) is not int or i <= 0 for i in ids)
    ):
        return jsonify(error="Invalid election selection"), 400

    results = []

    for eid in sorted(set(ids)):
        election = db.session.get(Election, eid)

        if election is None:
            return jsonify(error="Election not found"), 404

        counts = {}

        for table in (
            "candidates",
            "votes",
            "voter_participation",
            "demo_elections",
            "digital_result_queue",
            "non_secret_votes"
        ):
            counts[table] = db.session.execute(
                text(
                    f"SELECT COUNT(*) FROM {table} "
                    "WHERE election_id = :eid"
                ),
                {"eid": eid}
            ).scalar_one()

        counts["ballot_backup_queue"] = db.session.execute(
            text(
                "SELECT COUNT(*) FROM ballot_backup_queue q "
                "JOIN votes v ON v.id = q.vote_id "
                "WHERE v.election_id = :eid"
            ),
            {"eid": eid}
        ).scalar_one()

        eligible = (
            election.status == "closed"
            and election.privacy_mode == "secret"
            and election.title != FICTIONAL_ELECTION_TITLE
            and not vote_cloud_demo_enabled()
            and counts["demo_elections"] == 0
            and counts["digital_result_queue"] == 0
            and counts["non_secret_votes"] == 0
            and counts["ballot_backup_queue"] == 0
        )

        results.append({
            "id": election.id,
            "title": election.title,
            "status": election.status,
            "archived": election.is_archived,
            "counts": counts,
            "eligible_for_review": eligible,
            "deletion_authorized": (
                eligible and _local_test_review(election.id)
            )
        })

    return jsonify(
        elections=results,
        deletion_performed=False,
        authorization_required=True
    )


# Local-only test maintenance. All existing removal and archive protections remain.
def _local_test_database():
    from pathlib import Path
    if vote_cloud_demo_enabled():
        raise PermissionError("Cloud demo database is not eligible.")
    if request.remote_addr not in ("127.0.0.1", "::1"):
        raise PermissionError("Local access required.")
    url = db.engine.url
    expected = Path(current_app.instance_path, "secure_voting.db").resolve()
    if url.get_backend_name() != "sqlite" or not url.database:
        raise PermissionError("Local SQLite required.")
    if Path(url.database).resolve() != expected or url.query:
        raise PermissionError("Unexpected database path.")
    return expected


def _local_test_review(eid):
    from app.services.local_test_election_cleanup import cleanup
    try:
        cleanup(_local_test_database(), [eid])
        return True
    except Exception:
        return False


@admin_bp.route("/election-cleanup/delete-local-test", methods=["POST"])
@login_required
def delete_local_test_elections():
    from flask_login import login_fresh
    from flask_wtf.csrf import validate_csrf
    from wtforms.validators import ValidationError
    from app.services.local_test_election_cleanup import cleanup, CleanupBlocked

    if not admin_required() or not login_fresh():
        return jsonify(error="Fresh administrator login required."), 403
    try:
        validate_csrf(request.headers.get("X-CSRFToken"))
    except ValidationError:
        return jsonify(error="Invalid CSRF token."), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload.get("confirmation") != "DELETE CLOSED ELECTIONS LOCALLY":
        return jsonify(error="Explicit confirmation required."), 400
    actor = current_user.get_id()
    ids = payload.get("election_ids")
    try:
        database = _local_test_database()
        # Release any ORM read transaction before taking the SQLite write lock.
        db.session.rollback()
        counts = cleanup(database, ids, execute=True, actor=actor)
    except (CleanupBlocked, PermissionError) as exc:
        return jsonify(error=str(exc)), 409
    except Exception:
        current_app.logger.exception("Local test cleanup failed")
        return jsonify(error="Cleanup blocked. Check server log."), 500
    current_app.logger.warning("Academic/local election cleanup committed: actor=%s ids=%s counts=%s", actor, ids, counts)
    return jsonify(deletion_performed=True, counts=counts)
