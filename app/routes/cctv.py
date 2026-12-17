import os
import time
from datetime import datetime
import threading
import cv2
from flask import (
    Blueprint,
    Response,
    render_template,
    current_app,
    send_from_directory,
    abort,
    stream_with_context,
    jsonify,
)
from flask_login import current_user, login_required
from functools import wraps

from app.ai.detector import CCTVDetector

cctv_bp = Blueprint("cctv", __name__, url_prefix="/cctv")

_detector = None
_state_lock = threading.Lock()

IMAGE_INTERVAL_SECONDS = 3.0
VIOLATION_RESET_GRACE_SECONDS = 2.0

_violation_state = {
    "locked": False,
    "pending_since": None,
    "pending_reason": None,
    "last_violation_at": None,
    "warning_id": 0,
    "reason": None,
    "alert_type": None,
    "alert_message": "",
    "first_image": None,
    "second_image": None,
    "locked_at": None,
    "third_image": None,
    "evidence_count": 0,
    "stage": 0,
    "stage_id": 0,
}

def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            from flask import redirect, url_for
            return redirect(url_for("auth.login"))

        if getattr(current_user, "role", None) != "admin":
            abort(403)

        return view(*args, **kwargs)

    return wrapped


def get_detector():
    global _detector
    if _detector is None:
        _detector = CCTVDetector()
    return _detector


def get_snapshot_folder():
    folder = os.path.join(
        current_app.root_path, "static", "cctv_violations"
    )
    os.makedirs(folder, exist_ok=True)
    return folder


@cctv_bp.route("/")
@login_required
@admin_required
def index():
    return render_template("cctv/index.html")


@cctv_bp.route("/violations")
@login_required
@admin_required
def violations():
    folder = get_snapshot_folder()
    images = []

    for filename in os.listdir(folder):
        if filename.lower().endswith((".jpg", ".jpeg", ".png")):
            path = os.path.join(folder, filename)
            images.append({
                "filename": filename,
                "timestamp": datetime.fromtimestamp(
                    os.path.getmtime(path)
                ).strftime("%Y-%m-%d %H:%M:%S"),
            })

    images.sort(key=lambda item: item["timestamp"], reverse=True)

    return render_template("cctv/violations.html", images=images)


@cctv_bp.route("/violations/image/<path:filename>")
@login_required
@admin_required
def violation_image(filename):
    # Only serve image files from the dedicated snapshot directory.
    if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
        abort(404)

    return send_from_directory(get_snapshot_folder(), filename)


@cctv_bp.route("/violations/delete/<path:filename>", methods=["POST"])
@login_required
@admin_required
def delete_violation_image(filename):
    # Only allow image files.
    if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
        abort(404)

    folder = os.path.realpath(get_snapshot_folder())
    path = os.path.realpath(os.path.join(folder, filename))

    # Prevent access to files outside the CCTV image folder.
    if os.path.dirname(path) != folder:
        abort(404)

    if not os.path.isfile(path):
        abort(404)

    try:
        os.remove(path)
        current_app.logger.info(
            "Deleted CCTV violation image: %s", filename
        )
    except OSError:
        current_app.logger.exception(
            "Failed to delete CCTV violation image"
        )
        abort(500)

    from flask import redirect, url_for
    return redirect(url_for("admin.dashboard"))



@cctv_bp.route("/violations/delete-all", methods=["POST"])
@login_required
@admin_required
def delete_all_violation_images():
    folder = get_snapshot_folder()
    deleted_count = 0

    for filename in os.listdir(folder):
        if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
            continue

        path = os.path.realpath(os.path.join(folder, filename))

        # Only delete files directly inside the CCTV folder.
        if os.path.dirname(path) != os.path.realpath(folder):
            continue

        if not os.path.isfile(path):
            continue

        try:
            os.remove(path)
            deleted_count += 1
        except OSError:
            current_app.logger.exception(
                "Failed to delete CCTV violation image: %s", filename
            )

    current_app.logger.info(
        "Deleted %s CCTV violation images", deleted_count
    )

    from flask import redirect, url_for, flash
    flash(f"Deleted {deleted_count} CCTV violation image(s).", "success")
    return redirect(url_for("admin.dashboard"))


@cctv_bp.route("/status")
@login_required
def status():

    # Phase 11: Restrict CCTV access
    from flask import session

    if current_user.role != "admin":
        if not (
            current_user.role == "voter"
            and session.get("biometric_verified") is True
            and session.get("biometric_verified_user_id") == current_user.id
        ):
            return jsonify({
                "success": False,
                "message": "Authorized access required."
            }), 403

    """Return CCTV alerts and the current EVM lock state."""

    with _state_lock:
        state = dict(_violation_state)
        pending_since = state.get("pending_since")

    # Do not expose the internal timer value.
    state.pop("pending_since", None)

    state["pending"] = pending_since is not None
    state["image_interval_seconds"] = IMAGE_INTERVAL_SECONDS

    return jsonify(state), 200, {
        "Cache-Control": "no-store"
    }

@cctv_bp.route("/reset-lock", methods=["POST"])
@login_required
def reset_lock():

    # Phase 11: Restrict CCTV access
    from flask import session

    if current_user.role != "admin":
        if not (
            current_user.role == "voter"
            and session.get("biometric_verified") is True
            and session.get("biometric_verified_user_id") == current_user.id
        ):
            return jsonify({
                "success": False,
                "message": "Authorized access required."
            }), 403

    """Reset CCTV lock when the voter returns to Home."""

    with _state_lock:
        _violation_state["locked"] = False
        _violation_state["pending_since"] = None
        _violation_state["pending_reason"] = None
        _violation_state["last_violation_at"] = None

        _violation_state["reason"] = None
        _violation_state["alert_type"] = None
        _violation_state["alert_message"] = ""

        _violation_state["first_image"] = None
        _violation_state["second_image"] = None
        _violation_state["third_image"] = None

        _violation_state["locked_at"] = None
        _violation_state["evidence_count"] = 0
        _violation_state["stage"] = 0

        # Notify the browser that the state has changed.
        _violation_state["stage_id"] += 1

    current_app.logger.info(
        "CCTV lock reset after voter returned to Home."
    )

    return jsonify({
        "success": True,
        "message": "EVM lock reset."
    })

@cctv_bp.route("/video")
@login_required
def video():

    # Phase 11: Restrict CCTV access
    from flask import session

    if current_user.role != "admin":
        if not (
            current_user.role == "voter"
            and session.get("biometric_verified") is True
            and session.get("biometric_verified_user_id") == current_user.id
        ):
            return jsonify({
                "success": False,
                "message": "Authorized access required."
            }), 403

    return Response(
        stream_with_context(generate_frames()),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )

def generate_frames():

    from app.tools.component_health import record_component_health

    # Open the CCTV camera using DirectShow on Windows.
    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    if not camera.isOpened():
        record_component_health("cctv", "critical")
        camera.release()
        current_app.logger.error("Could not open CCTV camera.")
        return

    try:
        detector = get_detector()

        while True:
            success, frame = camera.read()

            if not success:
                record_component_health("cctv", "warning")
                current_app.logger.warning(
                    "Could not read a frame from the CCTV camera."
                )
                break

            result = detector.detect_frame(frame)
            annotated = result["annotated_frame"]

            people = int(result["people_count"])
            phones = int(result["phone_count"])

            # Determine the violation type and warning message.
            if phones > 0 and people > 2:
                alert_type = "BOTH"
                reason = (
                    "Mobile phone detected and more than two people detected."
                )
                alert_message = (
                    "Critical warning! Mobile phone detected and more than "
                    "two people are present. Please stop both violations."
                )

            elif phones > 0:
                alert_type = "PHONE"
                reason = "Mobile phone detected."
                alert_message = (
                    "Warning! Mobile phone detected. "
                    "Please stop this violation immediately."
                )

            elif people > 2:
                alert_type = "TOO_MANY_PEOPLE"
                reason = "More than two people detected."
                alert_message = (
                    "Warning! More than two people detected. "
                    "Only two people are allowed."
                )

            else:
                alert_type = None
                reason = None
                alert_message = ""

            status = "UNSAFE" if alert_type else "SAFE"
            color = (0, 0, 255) if alert_type else (0, 200, 0)

            cv2.putText(
                annotated,
                f"{status} | People: {people} | Phones: {phones}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                color,
                2,
            )

            now = time.monotonic()

            
            with _state_lock:

                if _violation_state["locked"]:
                    pass

                elif alert_type is not None:

                    pending_since = _violation_state["pending_since"]

                    # Start the sequence only once.
                    # Do not restart it if the detected violation
                    # changes from PHONE to BOTH or vice versa.
                    if pending_since is None:

                        timestamp = datetime.now().strftime(
                            "%Y%m%d_%H%M%S_%f"
                        )

                        first_filename = (
                            f"violation_first_{timestamp}.jpg"
                        )

                        first_path = os.path.join(
                            get_snapshot_folder(),
                            first_filename
                        )

                        if cv2.imwrite(first_path, annotated):

                            _violation_state["pending_since"] = now
                            _violation_state["pending_reason"] = alert_type
                            _violation_state["last_violation_at"] = now

                            _violation_state["warning_id"] += 1
                            _violation_state["reason"] = reason
                            _violation_state["alert_type"] = alert_type
                            _violation_state["alert_message"] = alert_message

                            _violation_state["first_image"] = first_filename
                            _violation_state["second_image"] = None
                            _violation_state["third_image"] = None

                            _violation_state["evidence_count"] = 1
                            _violation_state["stage"] = 1
                            _violation_state["stage_id"] += 1

                            current_app.logger.warning(
                                "First violation image saved: %s",
                                first_filename,
                            )

                    else:

                        # Remember the most recent detected violation.
                        _violation_state["last_violation_at"] = now

                        elapsed = now - pending_since

                        # Capture the SECOND image after the interval.
                        if (
                            _violation_state["evidence_count"] == 1
                            and elapsed >= IMAGE_INTERVAL_SECONDS
                        ):

                            timestamp = datetime.now().strftime(
                                "%Y%m%d_%H%M%S_%f"
                            )

                            second_filename = (
                                f"violation_second_{timestamp}.jpg"
                            )

                            second_path = os.path.join(
                                get_snapshot_folder(),
                                second_filename
                            )

                            if cv2.imwrite(second_path, annotated):

                                _violation_state["second_image"] = (
                                    second_filename
                                )

                                _violation_state["third_image"] = None
                                _violation_state["evidence_count"] = 2

                                # Stage 2 now means LOCKED.
                                _violation_state["stage"] = 2
                                _violation_state["stage_id"] += 1

                                # Lock immediately after saving image 2.
                                _violation_state["locked"] = True
                                _violation_state["locked_at"] = (
                                    datetime.now().isoformat()
                                )

                                current_app.logger.error(
                                    "Second violation image saved. "
                                    "VIRTUAL EVM LOCKED: %s",
                                    second_filename,
                                )

                else:

                    # Do not reset immediately when detection briefly
                    # disappears. Wait for a continuous clear period.
                    last_violation_at = (
                        _violation_state["last_violation_at"]
                    )

                    if (
                        _violation_state["pending_since"] is not None
                        and last_violation_at is not None
                        and now - last_violation_at
                        >= VIOLATION_RESET_GRACE_SECONDS
                    ):

                        _violation_state["pending_since"] = None
                        _violation_state["pending_reason"] = None
                        _violation_state["last_violation_at"] = None

                        _violation_state["reason"] = None
                        _violation_state["alert_type"] = None
                        _violation_state["alert_message"] = ""

                        _violation_state["first_image"] = None
                        _violation_state["second_image"] = None
                        _violation_state["third_image"] = None

                        _violation_state["evidence_count"] = 0
                        _violation_state["stage"] = 0
                        _violation_state["stage_id"] += 1
                        current_app.logger.info(
                            "CCTV violation cleared. Evidence sequence reset."
                        )


            # Encode the annotated frame for the browser video stream.
            ok, encoded = cv2.imencode(".jpg", annotated)

            if not ok:
                record_component_health("cctv", "warning")
                continue

            record_component_health("cctv", "healthy")

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + encoded.tobytes()
                + b"\r\n"
            )

    except Exception:
        record_component_health("cctv", "critical")
        raise

    finally:
        camera.release()
