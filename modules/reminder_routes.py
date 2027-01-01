import hmac
import os

from flask import Blueprint, abort, jsonify, request

from config import get_connection
from modules.reminders import send_due_reminders

reminder_bp = Blueprint("reminders", __name__)


@reminder_bp.route("/tasks/reminders")
def run_reminders():
    """Called by the scheduled GitHub Action. Refuses any request without the secret token."""
    expected = os.getenv("REMINDER_TOKEN", "")
    given = request.headers.get("X-Task-Token", "")
    if not expected or not hmac.compare_digest(given, expected):
        abort(403)

    conn = get_connection()
    try:
        sent = send_due_reminders(conn)
    finally:
        conn.close()
    return jsonify({"reminders_sent": sent})