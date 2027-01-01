from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from config import get_connection
from modules.auth import get_user_settings, login_required
from modules.formatting import format_datetime
from modules.group import MAX_INVITEES, parse_emails, resolve_people
from modules.notifications import get_user_contact, meeting_request_message, send_email
from modules.recurring import (
    MAX_OCCURRENCES,
    MIN_OCCURRENCES,
    create_series,
    respond_series,
    series_for_organizer,
)
from modules.reminders import cancel_and_notify

recurring_bp = Blueprint("recurring", __name__)
DURATIONS = [15, 30, 45, 60, 90, 120]


def _try_send(msg) -> bool:
    try:
        send_email(msg)
        return True
    except Exception:
        return False


@recurring_bp.route("/recurring", methods=["GET", "POST"])
@login_required
def recurring_page():
    user_id = session["user_id"]
    conn = get_connection()
    try:
        settings = get_user_settings(conn, user_id)
        if request.method == "POST":
            return _create(conn, user_id, settings)
        return render_template(
            "recurring.html",
            settings=settings,
            series=series_for_organizer(conn, user_id),
            tz=settings["timezone"],
            fmt=settings["time_format"],
            durations=DURATIONS,
            min_occ=MIN_OCCURRENCES,
            max_occ=MAX_OCCURRENCES,
        )
    finally:
        conn.close()


def _create(conn, user_id, settings):
    form = request.form
    try:
        title = (form.get("title") or "").strip()[:150] or "Recurring meeting"
        duration = int(form.get("duration", "30"))
        if duration not in DURATIONS:
            raise ValueError("Choose a valid duration")
        frequency = form.get("frequency", "")
        count = int(form.get("count", "0"))

        local = datetime.strptime(form.get("first", ""), "%Y-%m-%dT%H:%M")
        first_utc = local.replace(tzinfo=ZoneInfo(settings["timezone"])) \
            .astimezone(timezone.utc).replace(tzinfo=None)

        valid, invalid = parse_emails(form.get("emails", ""))
        if invalid:
            raise ValueError(f"These don't look like email addresses: {', '.join(invalid)}")
        if not valid:
            raise ValueError("Add at least one email address")
        if len(valid) > MAX_INVITEES:
            raise ValueError(f"You can invite up to {MAX_INVITEES} people")

        found, missing = resolve_people(conn, valid)
        if missing:
            raise ValueError(f"No Slotwise account for: {', '.join(missing)}")
        invitees = [p for p in found if p["id"] != user_id]
        if not invitees:
            raise ValueError("Add at least one other person")

        people = [(user_id, settings["timezone"])] + [(p["id"], p["timezone"]) for p in invitees]
        create_series(conn, user_id, title, duration, first_utc, frequency, count,
                      people, settings["timezone"])
    except (ValueError, KeyError) as err:
        flash(str(err))
        return redirect(url_for("recurring.recurring_page"))

    organizer = get_user_contact(conn, user_id)
    dashboard_url = url_for("dashboard_page", _external=True)
    for p in invitees:
        p_settings = get_user_settings(conn, p["id"])
        when = format_datetime(first_utc, p_settings["timezone"], p_settings["time_format"])
        _try_send(meeting_request_message(
            p["email"], organizer["full_name"], f"{title} (recurring)",
            f"{when} ({count} {frequency} meetings)", dashboard_url,
        ))

    flash(f"Recurring request sent: {count} {frequency} meetings")
    return redirect(url_for("recurring.recurring_page"))


@recurring_bp.route("/recurring/<int:series_id>/cancel", methods=["POST"])
@login_required
def cancel_recurring(series_id):
    conn = get_connection()
    try:
        cancelled = cancel_and_notify(conn, series_id, session["user_id"])
        flash(f"Cancelled {cancelled} upcoming meetings. Invitees have been emailed."
              if cancelled else "Nothing upcoming to cancel")
        return redirect(url_for("recurring.recurring_page"))
    finally:
        conn.close()


@recurring_bp.route("/recurring/<int:series_id>/respond", methods=["POST"])
@login_required
def respond_recurring(series_id):
    response = request.form.get("response", "")
    conn = get_connection()
    try:
        try:
            done = respond_series(conn, series_id, session["user_id"], response)
        except ValueError as err:
            flash(str(err))
            return redirect(url_for("dashboard_page"))
        verb = "accepted" if response == "accepted" else "declined"
        flash(f"You {verb} {done} meetings in this series" if done
              else "No meetings in this series are waiting for your reply")
        return redirect(url_for("dashboard_page"))
    finally:
        conn.close()