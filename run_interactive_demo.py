import secrets
import os
import argparse

from interactive_demo_storage import save_demo_result
from interactive_demo_sync import synchronize_demo_results
from run_synthetic_export import create_export_app
from app.extensions import db
from app.models import SyntheticResultOutbox
from app.services.vote_sync_security import verify_fictional_database_identity
from flask import Flask, request, render_template_string
from flask_wtf.csrf import CSRFProtect
from app.services.interactive_demo_payload import (
    generate_interactive_demo_payload
)

app = Flask(__name__)
app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
app.config["SESSION_COOKIE_NAME"] = "fictional_demo_session"

app.config['SECRET_KEY'] = secrets.token_hex(32)
app.config['MAX_CONTENT_LENGTH'] = 4096
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'
CSRFProtect(app)

PAGE = """
<!DOCTYPE html>
<html>
<head>
    <title>Fictional Voting Demonstration</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            background: #eef2f7;
            padding: 40px;
        }
        .container {
            max-width: 650px;
            margin: auto;
            background: white;
            padding: 30px;
            border-radius: 12px;
        }
        h1 { color: #17365d; }
        .notice {
            background: #fff3cd;
            padding: 12px;
            border-radius: 6px;
        }
        .candidate {
            display: block;
            padding: 16px;
            border: 1px solid #ddd;
            margin: 12px 0;
            border-radius: 6px;
        }
        button {
            background: #17365d;
            color: white;
            padding: 14px;
            width: 100%;
            border: none;
            border-radius: 6px;
            cursor: pointer;
        }
        .receipt {
            background: #e8f5e9;
            padding: 20px;
            margin-top: 20px;
            overflow-wrap: anywhere;
        }
    </style>
</head>
<body>
<div class="container">
    <h1>Virtual EVM</h1>

    <div class="notice">
        FICTIONAL DEMONSTRATION ONLY.
        Not a real election.
    </div>

    {% if receipt %}
        <div class="receipt">
            <h2>Fictional Demonstration Result Saved</h2>
            <p>Your Serial Number:</p>
            <strong>{{ receipt }}</strong>
            <p>Cloud synchronization: {{ sync_status }}</p>
        </div>
        <p><a href="/">Start New Demonstration</a></p>
    {% else %}
        <form method="POST">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            {% for candidate in candidates %}
                <label class="candidate">
                    <input type="radio"
                           name="candidate"
                           value="{{ candidate }}"
                           required>
                    {{ candidate }}
                </label>
            {% endfor %}
            <button type="submit">Submit Demo Vote</button>
        </form>
    {% endif %}
</div>
</body>
</html>
"""

CANDIDATES = [
    "Fictional Candidate A",
    "Fictional Candidate B",
    "Fictional Candidate C"
]



def get_sync_status(serial_number):

    export_app = create_export_app()

    with export_app.app_context():

        try:
            verify_fictional_database_identity()

            record = SyntheticResultOutbox.query.filter_by(
                serial_number=serial_number
            ).one_or_none()

            if record is None:
                return "Record not found"

            if record.status == "synced":
                return "Successfully synchronized"

            if record.status == "failed":
                return "Export failed; saved locally"

            return "Pending; saved locally"

        finally:
            db.session.rollback()
            db.session.remove()
            db.engine.dispose()


@app.route("/", methods=["GET", "POST"])
def demo():

    receipt = None
    sync_status = "Not started"

    if request.method == "POST":

        if request.remote_addr != "127.0.0.1":
            return "Local demonstration only", 403

        candidate = request.form.get("candidate")

        if candidate not in CANDIDATES:
            return "Invalid fictional candidate", 400

        try:
            receipt = save_demo_result(
                candidate,
                app.config.get("DEMO_OPERATOR_TOKEN")
            )

        except PermissionError:
            return "Demonstration authorization rejected", 403

        except Exception:
            app.logger.exception("Fictional storage failed")
            return "Demonstration storage failed", 500

        try:
            synchronize_demo_results()

        except Exception:
            app.logger.warning("Fictional export attempt failed")

        try:
            sync_status = get_sync_status(receipt)

        except Exception:
            sync_status = "Saved locally; status unavailable"

    return render_template_string(
        PAGE,
        candidates=CANDIDATES,
        receipt=receipt,
        sync_status=sync_status
    )


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Independent fictional EVM demonstration"
    )

    parser.add_argument(
        "--fictional-only",
        action="store_true",
        required=True
    )

    parser.parse_args()

    token = secrets.token_hex(32)

    os.environ["INTERACTIVE_DEMO_OPERATOR_TOKEN"] = token
    app.config["DEMO_OPERATOR_TOKEN"] = token

    print("FICTIONAL DEMONSTRATION MODE")
    print("Normal voting database will not be used.")

    app.run(
        host="127.0.0.1",
        port=5001,
        debug=False,
        threaded=False
    )
