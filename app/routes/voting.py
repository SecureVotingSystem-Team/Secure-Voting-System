from app.services.vote_sync_service import queue_vote_for_cloud
from app.services.ballot_backup_service import queue_ballot_backup
from app.services.non_secret_vote_service import queue_non_secret_vote
from flask import current_app
from app.services.demo_election_service import is_registered_demo
from sqlalchemy.exc import IntegrityError
from datetime import datetime
import secrets
from flask import (
    Blueprint,
    render_template,
    session,
    redirect,
    url_for,
    request,
    jsonify
)
from flask_login import current_user
from app.extensions import db
from app.security.encryption import encrypt_vote_choice
from app.models import (
    Election,
    Candidate,
    Vote,
    VoterParticipation
)
from app.routes.cctv import _state_lock, _violation_state

voting_bp = Blueprint(
    "voting",
    __name__,
    url_prefix="/vote"
)

# ============================================================
# AVAILABLE ELECTIONS
# ============================================================


# Phase 11: Enforce authenticated biometric identity
def is_verified_voter():
    return (
        current_user.is_authenticated
        and current_user.role == "voter"
        and session.get("biometric_verified") is True
        and session.get("biometric_verified_user_id") == current_user.id
    )


@voting_bp.route("/elections")
def elections():

    # --------------------------------------------------------
    # BIOMETRIC VERIFICATION IS REQUIRED
    # --------------------------------------------------------

    if not is_verified_voter():

        return redirect(
            url_for(
                "auth.face_login",
                next=url_for("voting.elections")
            )
        )

    # --------------------------------------------------------
    # GET ALL ACTIVE ELECTIONS
    # --------------------------------------------------------

    elections = (
        Election.query
        .filter_by(status="active")
        .order_by(Election.start_date.asc())
        .all()
    )

    return render_template(
        "elections.html",
        elections=elections
    )

# ============================================================
# DIRECT EVM ROUTE
# ============================================================

@voting_bp.route(
    "/evm"
)
def direct_virtual_evm():

    # --------------------------------------------------------
    # Biometric verification is mandatory.
    # --------------------------------------------------------

    if not is_verified_voter():

        return redirect(
            url_for(
                "auth.face_login",
                next=url_for(
                    "voting.elections"
                )
            )
        )

    # --------------------------------------------------------
    # IMPORTANT:
    #
    # Never automatically choose an election.
    #
    # Send the voter to the election selection page.
    # --------------------------------------------------------

    return redirect(
        url_for(
            "voting.elections"
        )
    )


# ============================================================
# ELECTION DETAILS
# ============================================================

@voting_bp.route(
    "/election/<int:election_id>"
)
def election_details(election_id):

    if not is_verified_voter():

        return redirect(
            url_for(
                "auth.face_login",
                next=url_for(
                    "voting.direct_virtual_evm"
                )
            )
        )


    election = Election.query.get_or_404(
        election_id
    )


    now = datetime.now()

    is_active = (
        election.status == "active"
        and election.start_date <= now
        and election.end_date >= now
    )


    return render_template(
        "election_details.html",
        election=election,
        is_active=is_active
    )


# ============================================================
# SPECIFIC ELECTION VIRTUAL EVM
# ============================================================

@voting_bp.route(
    "/election/<int:election_id>/evm"
)
def virtual_evm(election_id):

    if not is_verified_voter():

        return redirect(
            url_for(
                "auth.face_login",
                next=url_for(
                    "voting.direct_virtual_evm"
                )
            )
        )


    election = Election.query.get_or_404(
        election_id
    )


    now = datetime.now()

    is_active = (
        election.status == "active"
        and election.start_date <= now
        and election.end_date >= now
    )


    if not is_active:

        return (
            "This election is not currently open.",
            403
        )


    # --------------------------------------------------------
    # REQUIRE AUTHENTICATED VOTER
    # --------------------------------------------------------

    if not current_user.is_authenticated:

        return (
            "Voter authentication is required.",
            401
        )


    # --------------------------------------------------------
    # PREVENT SECOND VOTE
    # --------------------------------------------------------

    participation = (
        VoterParticipation.query
        .filter_by(
            user_id=current_user.id,
            election_id=election.id
        )
        .first()
    )


    if participation:

        return render_template(
            "vote_recorded.html",
            election=election
        )


    return render_template(
        "virtual_evm.html",
        election=election
    )


# ============================================================
# CAST VOTE
# ============================================================

@voting_bp.route(
    "/election/<int:election_id>/cast",
    methods=["POST"]
)
def cast_vote(election_id):

    # --------------------------------------------------------
    # BIOMETRIC VERIFICATION REQUIRED
    # --------------------------------------------------------

    if not is_verified_voter():

        return jsonify({
            "success": False,
            "message":
                "Biometric verification required."
        }), 401


    # --------------------------------------------------------
    # USER MUST BE LOGGED IN
    # --------------------------------------------------------

    if not current_user.is_authenticated:

        return jsonify({
            "success": False,
            "message":
                "Voter authentication required."
        }), 401


    # --------------------------------------------------------
    # GET ELECTION
    # --------------------------------------------------------

    election = Election.query.get_or_404(
        election_id
    )

    if is_registered_demo(election.id):
        return jsonify({
            "success": False,
            "message": "Actual voting is disabled for synthetic elections."
        }), 403


    # --------------------------------------------------------
    # CCTV SECURITY LOCK CHECK
    # --------------------------------------------------------

    with _state_lock:
        cctv_locked = _violation_state["locked"]

    if cctv_locked:
        return jsonify({
            "success": False,
            "message": (
                "Voting is blocked because the Virtual EVM "
                "has been locked due to repeated CCTV violations."
            )
        }), 403


    # --------------------------------------------------------
    # CHECK ELECTION IS ACTIVE
    # --------------------------------------------------------

    now = datetime.now()

    is_active = (
        election.status == "active"
        and election.start_date <= now
        and election.end_date >= now
    )


    if not is_active:

        return jsonify({
            "success": False,
            "message":
                "This election is not currently open."
        }), 403


    # --------------------------------------------------------
    # GET SELECTED CANDIDATE
    # --------------------------------------------------------

    data = request.get_json(
        silent=True
    ) or {}



    # Validate request payload.
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid voting request."
        }), 400

    # Validate election privacy mode.
    if election.privacy_mode not in ("secret", "non_secret"):
        return jsonify({
            "success": False,
            "message": "Invalid election privacy configuration."
        }), 403

    # Require explicit acknowledgement for non-secret voting.
    if election.privacy_mode == "non_secret":

        from app.services.non_secret_authorization import (
            require_non_secret_authorization
        )

        try:

            require_non_secret_authorization(
                election,
                data
            )

        except PermissionError as error:

            if str(error) in (
                "CONSENT_REQUIRED",
                "INVALID_NOTICE_VERSION"
            ):

                return jsonify({
                    "success": False,
                    "message": (
                        "You must acknowledge the non-secret "
                        "voting privacy notice before voting."
                    )
                }), 400

            return jsonify({
                "success": False,
                "message": "Non-secret voting is not authorized."
            }), 403

        except Exception:

            return jsonify({
                "success": False,
                "message": "Voting authorization validation failed."
            }), 403

        # Retain safety lock pending full integration testing.
        return jsonify({
            "success": False,
            "message": "Non-secret voting is not enabled yet."
        }), 403

    candidate_id = data.get(
        "candidate_id"
    )


    if not candidate_id:

        return jsonify({
            "success": False,
            "message":
                "Please select a candidate."
        }), 400


    try:

        candidate_id = int(
            candidate_id
        )

    except (
        TypeError,
        ValueError
    ):

        return jsonify({
            "success": False,
            "message":
                "Invalid candidate."
        }), 400


    # --------------------------------------------------------
    # VERIFY CANDIDATE BELONGS TO THIS ELECTION
    # --------------------------------------------------------

    candidate = Candidate.query.filter_by(

        id=candidate_id,

        election_id=election.id

    ).first()


    if not candidate:

        return jsonify({
            "success": False,
            "message":
                "Invalid candidate for this election."
        }), 400


    # --------------------------------------------------------
    # CHECK DUPLICATE VOTE
    # --------------------------------------------------------

    existing_participation = (
        VoterParticipation.query
        .filter_by(
            user_id=current_user.id,
            election_id=election.id
        )
        .first()
    )


    if existing_participation:

        return jsonify({
            "success": False,
            "message":
                "You have already voted in this election."
        }), 409


    # --------------------------------------------------------
    # CREATE RANDOM ANONYMOUS TOKEN
    #
    # IMPORTANT:
    # This Vote record does NOT contain the voter ID.
    # --------------------------------------------------------

    encrypted_candidate = encrypt_vote_choice(
        candidate.id
    )

    anonymous_token = secrets.token_urlsafe(48)

    serial_number = (
        f"VOTE-{election.id}-"
        f"{secrets.token_hex(8).upper()}"
    )

    vote = Vote(
        election_id=election.id,
        encrypted_candidate=encrypted_candidate,
        serial_number=serial_number,
        anonymous_token=anonymous_token
    )

    # --------------------------------------------------------
    # RECORD THAT USER PARTICIPATED
    #
    # This table prevents another vote.
    # It does NOT contain the candidate choice.
    # --------------------------------------------------------

    participation = VoterParticipation(

        user_id=current_user.id,

        election_id=election.id

    )


    db.session.add(vote)

    db.session.add(participation)


    # --------------------------------------------------------
    # SAVE BOTH RECORDS
    # --------------------------------------------------------

    try:

        from app.services.local_test_election_cleanup import is_local_test
        if is_local_test(election.id):
            if election.privacy_mode != "secret":
                raise PermissionError("LOCAL_TEST_SECRET_ONLY")
            # Local-only ballots: do not enqueue any cloud transmission.
            pass
        elif election.privacy_mode == "non_secret":
            queue_non_secret_vote(
                vote, candidate, election, data
            )

        elif (
            current_app.config.get("BALLOT_BACKUP_QUEUE_ENABLED", False)
            and current_app.config.get("MAIN_FIREBASE_SYNC_ENABLED", False)
            and not current_app.config.get("VOTE_CLOUD_DEMO_ENABLED", False)
            and election.id != 1
            and election.id in current_app.config.get(
                "MAIN_AUTHORIZED_ELECTION_IDS", ()
            )
        ):
            queue_ballot_backup(vote)
        else:
            queue_vote_for_cloud(vote, candidate)
        db.session.commit()

    except IntegrityError:

        db.session.rollback()

        existing = VoterParticipation.query.filter_by(
            user_id=current_user.id,
            election_id=election_id
        ).first()

        if existing:
            return jsonify({
                "success": False,
                "message": "You have already voted in this election."
            }), 409

        return jsonify({
            "success": False,
            "message": "Vote could not be recorded."
        }), 500

    except Exception:

        db.session.rollback()

        print("Vote transaction failed.")

        return jsonify({
            "success": False,
            "message":
                "Vote could not be recorded."
        }), 500

    # --------------------------------------------------------
    # STORE SERIAL NUMBER FOR RECEIPT PAGE
    # --------------------------------------------------------

    session["last_vote_serial"] = serial_number
    session["last_vote_election_id"] = election.id

    # --------------------------------------------------------
    # SUCCESS
    # --------------------------------------------------------

    return jsonify({

    "success": True,

    "message":
        "Your vote has been recorded successfully.",

    "serial_number":
        serial_number,

    "redirect":
        url_for(
            "voting.vote_recorded",
            election_id=election.id
        )

    })


# ============================================================
# VOTE RECORDED PAGE
# ============================================================

@voting_bp.route(
    "/election/<int:election_id>/recorded"
)
def vote_recorded(election_id):

    # --------------------------------------------------------
    # ONLY VERIFIED VOTER
    # --------------------------------------------------------

    if not is_verified_voter():

        return redirect(
            url_for("home")
        )


    election = Election.query.get_or_404(
        election_id
    )


    # --------------------------------------------------------
    # GET LAST VOTE SERIAL NUMBER
    # --------------------------------------------------------

    from flask import make_response
    from flask_login import logout_user

    receipt_election_id = session.pop(
        "last_vote_election_id", None
    )

    serial_number = session.pop(
        "last_vote_serial", None
    )

    if not serial_number or receipt_election_id != election_id:
        return redirect(url_for("home"))

    response = make_response(render_template(
        "vote_recorded.html",
        election=election,
        serial_number=serial_number
    ))

    logout_user()

    session.pop("biometric_verified", None)
    session.pop("biometric_verified_user_id", None)
    session.pop("webauthn_login_challenge", None)
    session.pop("webauthn_login_user_id", None)

    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, private"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"

    return response