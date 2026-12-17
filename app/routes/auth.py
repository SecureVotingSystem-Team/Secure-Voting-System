import base64
import secrets
import threading
from urllib.parse import urlsplit
import cv2
import numpy as np
from app.ai.face_recognition import FaceRecognitionEngine
from app.services.face_templates import (
    encrypt_embedding,
    decrypt_embedding
)
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    current_app,
    session
)

from flask_login import (
    login_user,
    logout_user,
    login_required,
    current_user
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)




from app.extensions import db

from app.models import (
    User,
    FaceCredential
)


auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/auth"
)
# ============================================================
# FACE RECOGNITION HELPERS
# ============================================================

_face_engine_lock = threading.Lock()


def get_face_engine():
    """
    Load the face recognition models once per Flask process.
    """

    engine = current_app.extensions.get(
        "face_recognition_engine"
    )

    if engine is None:
        with _face_engine_lock:
            engine = current_app.extensions.get(
                "face_recognition_engine"
            )

            if engine is None:
                engine = FaceRecognitionEngine()

                current_app.extensions[
                    "face_recognition_engine"
                ] = engine

    return engine


def decode_face_image(image_data):
    """
    Convert a browser webcam image into an OpenCV image.
    """

    if not isinstance(image_data, str) or not image_data:
        raise ValueError("Please capture a face image.")

    if len(image_data) > 7_000_000:
        raise ValueError("Image is too large. Please capture a smaller image.")

    if "," in image_data:
        image_data = image_data.split(",", 1)[1]

    try:
        image_bytes = base64.b64decode(
            image_data,
            validate=True
        )
    except Exception:
        raise ValueError("Invalid image data.")

    if not image_bytes:
        raise ValueError("Empty image received.")

    if len(image_bytes) > 5_000_000:
        raise ValueError("Image is too large.")

    image_array = np.frombuffer(
        image_bytes,
        dtype=np.uint8
    )

    frame = cv2.imdecode(
        image_array,
        cv2.IMREAD_COLOR
    )

    if frame is None:
        raise ValueError("Could not read the captured image.")

    height, width = frame.shape[:2]

    if width < 100 or height < 100:
        raise ValueError("Image resolution is too low.")

    return frame


def get_face_embedding(image_data):
    """
    Extract exactly one face embedding from the submitted image.
    """

    frame = decode_face_image(image_data)

    from app.tools.component_health import record_component_health

    try:
        engine = get_face_engine()
    except Exception:
        record_component_health("face_verification", "critical")
        raise

    try:
        with _face_engine_lock:
            embedding = engine.extract_single_face_embedding(
                frame
            )
    except ValueError:
        # Invalid face input is not necessarily a service failure.
        raise
    except Exception:
        record_component_health("face_verification", "warning")
        raise

    if embedding is not None:
        record_component_health("face_verification", "healthy")

    return embedding


def get_safe_face_redirect(value):
    """
    Allow only local application paths as redirect destinations.
    """

    if not isinstance(value, str):
        return "/vote/elections"

    parsed = urlsplit(value)

    if (
        value.startswith("/")
        and not value.startswith("//")
        and not parsed.netloc
    ):
        return value

    return "/vote/elections"
# ============================================================
# NORMAL ACCOUNT REGISTRATION
# ============================================================

@auth_bp.route(
    "/register",
    methods=["GET", "POST"]
)
@login_required
def register():

    # Phase 11: Administrator-supervised voter enrollment
    if current_user.role != "admin":
        return "Administrator-supervised enrollment required.", 403


    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        email = request.form.get(
            "email",
            ""
        ).strip().lower()

        password = request.form.get(
            "password",
            ""
        )

        if not username or not email or not password:

            flash("All fields are required.")

            return redirect(
                url_for("auth.register")
            )

        existing_user = User.query.filter(
            (User.username == username) |
            (User.email == email)
        ).first()

        if existing_user:

            flash(
                "Username or email already exists."
            )

            return redirect(
                url_for("auth.register")
            )

        password_hash = generate_password_hash(
            password
        )

        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            role="voter"
        )

        db.session.add(user)
        db.session.commit()

        flash(
            "Registration successful. "
            "You can now log in and set up biometric verification."
        )

        return redirect(
            url_for("auth.login")
        )

    return render_template(
        "register.html"
    )


# ============================================================
# PASSWORD LOGIN
# ============================================================

# ============================================================
# ADMIN LOGIN
# ============================================================

@auth_bp.route(
    "/login",
    methods=["GET", "POST"]
)
def login():

    # --------------------------------------------------------
    # IMPORTANT:
    #
    # Do NOT automatically redirect an already logged-in
    # voter to the voter dashboard.
    #
    # This allows a voter session to be replaced by an
    # administrator login.
    # --------------------------------------------------------

    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )


        # ----------------------------------------------------
        # ADMIN ONLY
        # ----------------------------------------------------

        user = User.query.filter_by(
            username=username,
            role="admin"
        ).first()


        # ----------------------------------------------------
        # CHECK ADMIN PASSWORD
        # ----------------------------------------------------

        if user and check_password_hash(
            user.password_hash,
            password
        ):

            # ------------------------------------------------
            # Clear any previous voter session.
            # ------------------------------------------------

            logout_user()

            session.pop(
                "biometric_verified",
                None
            )
            session.pop(
                "biometric_verified_user_id",
                None
            )

            session.pop(
                "webauthn_login_challenge",
                None
            )

            session.pop(
                "webauthn_login_user_id",
                None
            )

            session.pop(
                "webauthn_login_next",
                None
            )


            # ------------------------------------------------
            # Login administrator
            # ------------------------------------------------

            login_user(user)


            # ------------------------------------------------
            # Make absolutely sure this is an admin.
            # ------------------------------------------------

            if current_user.role != "admin":

                logout_user()

                flash(
                    "Administrator authentication failed."
                )

                return redirect(
                    url_for("auth.login")
                )


            flash(
                "Administrator login successful."
            )


            # ------------------------------------------------
            # GO DIRECTLY TO ADMIN DASHBOARD
            # ------------------------------------------------

            return redirect(
                url_for("admin.dashboard")
            )


        # ----------------------------------------------------
        # INVALID ADMIN LOGIN
        # ----------------------------------------------------

        flash(
            "Invalid administrator username or password."
        )


    # --------------------------------------------------------
    # ALWAYS SHOW ADMIN LOGIN PAGE
    # --------------------------------------------------------

    return render_template(
        "login.html"
    )

# ============================================================
# VOTER DASHBOARD
# ============================================================

@auth_bp.route(
    "/dashboard"
)
@login_required
def dashboard():

    return render_template(
        "dashboard.html",
        user=current_user
    )


# ============================================================
# LOGOUT
# ============================================================

@auth_bp.route(
    "/logout",
    methods=["POST"]
)
@login_required
def logout():

    logout_user()

    session.pop(
        "biometric_verified",
        None
    )
    session.pop(
        "biometric_verified_user_id",
        None
    )

    session.pop(
        "webauthn_login_challenge",
        None
    )

    session.pop(
        "webauthn_login_next",
        None
    )

    session.pop(
        "webauthn_login_user_id",
        None
    )

    flash(
        "You have been logged out."
    )

    return redirect(
        url_for("auth.login")
    )


# ============================================================
# BIOMETRIC / PASSKEY SETUP PAGE
# ============================================================

# ============================================================
# CREATE WEBAUTHN REGISTRATION OPTIONS
# ============================================================




# ============================================================
# VERIFY WEBAUTHN REGISTRATION
# ============================================================


# ============================================================
# BIOMETRIC LOGIN PAGE
# ============================================================


# ============================================================
# CREATE WEBAUTHN AUTHENTICATION OPTIONS
# ============================================================



# ============================================================
# VERIFY BIOMETRIC LOGIN
# ============================================================


# ============================================================
# FACE REGISTRATION PAGE
# ============================================================

@auth_bp.route(
    "/face/setup",
    methods=["GET"]
)
def face_setup():


    return render_template(
        "face_setup.html"
    )


# ============================================================
# FACE VERIFICATION PAGE
# ============================================================

@auth_bp.route(
    "/face/login",
    methods=["GET"]
)
def face_login():

    next_url = get_safe_face_redirect(
        request.args.get(
            "next",
            "/vote/elections"
        )
    )

    session["face_login_next"] = next_url

    # Show only voters who have registered a face template.
    voters = (
        User.query
        .join(
            FaceCredential,
            FaceCredential.user_id == User.id
        )
        .filter(
            User.role == "voter"
        )
        .order_by(
            User.username.asc()
        )
        .all()
    )

    return render_template(
        "face_login.html",
        voters=voters
    )


# ============================================================
# REGISTER VOTER FACE
# ============================================================

@auth_bp.route(
    "/biometric/face-register",
    methods=["POST"]
)
def biometric_face_register():


    data = request.get_json(silent=True) or {}

    username = data.get(
        "username",
        ""
    )

    username = (
        username.strip()
        if isinstance(username, str)
        else ""
    )

    image_data = data.get("image")

    if not username:
        return jsonify({
            "success": False,
            "message": "Please enter a username."
        }), 400

    # Do not allow an administrator to register as a voter.
    admin_user = User.query.filter_by(
        username=username,
        role="admin"
    ).first()

    if admin_user:
        return jsonify({
            "success": False,
            "message": "Administrator accounts cannot register voter faces."
        }), 403

    # First extract the face. This avoids creating an account
    # if the submitted image is invalid.
    try:
        embedding = get_face_embedding(image_data)

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except Exception:
        current_app.logger.exception(
            "Face registration processing failed."
        )

        return jsonify({
            "success": False,
            "message": "Face processing failed. Please try again."
        }), 500

    # Find an existing voter account.
    user = User.query.filter_by(
        username=username,
        role="voter"
    ).first()

    # Reject duplicate face registration.
    if user:
        existing_face = FaceCredential.query.filter_by(
            user_id=user.id
        ).first()

        if existing_face:
            return jsonify({
                "success": False,
                "message": "A face is already registered for this username."
            }), 409

    # Create an account if this username does not exist.
    if not user:

        from app.services.vote_sync_security import (
            vote_cloud_demo_enabled,
            require_vote_cloud_demo_environment
        )

        if vote_cloud_demo_enabled():

            require_vote_cloud_demo_environment()

            if not username.startswith("fictional_"):
                return jsonify({
                    "success": False,
                    "message": "Fictional username required."
                }), 400

            placeholder_email = (
                f"{username}.{secrets.token_hex(8)}@example.invalid"
            )

        else:

            placeholder_email = (
                f"{username}.{secrets.token_hex(8)}@biometric.local"
            )

        placeholder_password = secrets.token_urlsafe(32)

        user = User(
            username=username,
            email=placeholder_email,
            password_hash=generate_password_hash(
                placeholder_password
            ),
            role="voter"
        )

        db.session.add(user)

        try:
            db.session.flush()

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Could not create biometric voter account."
            )

            return jsonify({
                "success": False,
                "message": "Could not create the voter account."
            }), 500

    # Encrypt the face embedding before database storage.
    try:
        encrypted_embedding = encrypt_embedding(
            embedding
        )

        face_credential = FaceCredential(
            user_id=user.id,
            encrypted_embedding=encrypted_embedding,
            model_name=FaceRecognitionEngine.MODEL_NAME
        )

        db.session.add(face_credential)
        db.session.commit()

    except Exception:
        db.session.rollback()

        current_app.logger.exception(
            "Could not save encrypted face template."
        )

        return jsonify({
            "success": False,
            "message": "Face registration could not be saved."
        }), 500

    return jsonify({
        "success": True,
        "message": f"Face registered successfully for {user.username}."
    })


# ============================================================
# VERIFY VOTER FACE
# ============================================================

@auth_bp.route(
    "/biometric/face-login",
    methods=["POST"]
)
def biometric_face_login():

    data = request.get_json(silent=True) or {}

    username = data.get(
        "username",
        ""
    )

    username = (
        username.strip()
        if isinstance(username, str)
        else ""
    )

    image_data = data.get("image")

    if not username:
        return jsonify({
            "success": False,
            "message": "Please select your username."
        }), 400

    # Clear any previous face verification state before
    # attempting a new face verification.
    session.pop("biometric_verified", None)
    session.pop("biometric_verified_user_id", None)

    # Find the selected voter.
    user = User.query.filter_by(
        username=username,
        role="voter"
    ).first()

    if not user:
        return jsonify({
            "success": False,
            "message": "Voter verification failed."
        }), 401

    # Find the face template belonging to this voter only.
    face_credential = FaceCredential.query.filter_by(
        user_id=user.id
    ).first()

    if not face_credential:
        return jsonify({
            "success": False,
            "message": "No face is registered for this username."
        }), 404

    # Extract a fresh embedding from the webcam image.
    try:
        captured_embedding = get_face_embedding(
            image_data
        )

        registered_embedding = decrypt_embedding(
            face_credential.encrypted_embedding
        )

        similarity = FaceRecognitionEngine.cosine_similarity(
            captured_embedding,
            registered_embedding
        )

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except Exception:
        current_app.logger.exception(
            "Face verification processing failed."
        )

        return jsonify({
            "success": False,
            "message": "Face verification could not be completed."
        }), 500

    # This is a starting value for testing, not a universally
    # reliable threshold. Calibrate it using genuine and
    # different-person samples before relying on it.
    threshold = float(
        current_app.config.get(
            "FACE_MATCH_THRESHOLD",
            0.40
        )
    )

    if similarity < threshold:
        return jsonify({
            "success": False,
            "message": "Face does not match the selected username."
        }), 401

    # Successful match: replace any existing login session
    # with the verified voter account.
    logout_user()

    login_user(user)

    session["biometric_verified"] = True

    # Bind verification to this exact voter.
    session["biometric_verified_user_id"] = user.id

    # Clear any old passkey login challenge information.
    session.pop("webauthn_login_challenge", None)
    session.pop("webauthn_login_user_id", None)

    next_url = get_safe_face_redirect(
        session.pop(
            "face_login_next",
            "/vote/elections"
        )
    )

    return jsonify({
        "success": True,
        "message": "Face verification successful.",
        "similarity": round(similarity, 4),
        "redirect": next_url
    })
# ============================================================
# ADMIN REGISTRATION
# ============================================================

@auth_bp.route(
    "/admin/register",
    methods=["GET", "POST"]
)
def admin_register():
    import os
    import hmac

    registration_code = os.environ.get(
        "ADMIN_REGISTRATION_CODE", ""
    )

    if not registration_code:
        return "Admin registration is disabled.", 403

    if request.method == "POST":
        supplied_code = request.form.get(
            "registration_code", ""
        )

        if not hmac.compare_digest(
            supplied_code.encode("utf-8"),
            registration_code.encode("utf-8")
        ):
            flash("Invalid admin registration code.")
            return redirect(url_for("auth.admin_register"))

        new_password = request.form.get("password", "")

        if not 12 <= len(new_password) <= 128:
            flash("Password must contain 12 to 128 characters.")
            return redirect(url_for("auth.admin_register"))

        new_username = request.form.get("username", "").strip()

        if not 1 <= len(new_username) <= 50:
            flash("Username must contain 1 to 50 characters.")
            return redirect(url_for("auth.admin_register"))


    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )

        confirm_password = request.form.get(
            "confirm_password",
            ""
        )

        if not username or not password:

            flash(
                "Username and password are required."
            )

            return redirect(
                url_for("auth.admin_register")
            )

        if password != confirm_password:

            flash(
                "Passwords do not match."
            )

            return redirect(
                url_for("auth.admin_register")
            )

        existing_user = User.query.filter_by(
            username=username
        ).first()

        if existing_user:

            flash(
                "This username already exists."
            )

            return redirect(
                url_for("auth.admin_register")
            )

        password_hash = generate_password_hash(
            password
        )

        admin = User(

            username=username,

            email=f"{username}@admin.local",

            password_hash=password_hash,

            role="admin"

        )

        db.session.add(admin)

        db.session.commit()

        flash(
            "Admin registration successful. "
            "You can now log in."
        )

        return redirect(
            url_for("auth.login")
        )

    return render_template(
        "admin_register.html"
    )