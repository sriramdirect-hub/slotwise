from datetime import datetime, timezone

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from config import get_connection
from modules.auth import get_user_settings, login_required
from modules.availability import load_busy_time
from modules.bookings import create_meeting
from modules.formatting import format_datetime
from modules.group import (
    MAX_INVITEES,
    availability_heatmap,
    local_label,
    parse_emails,
    resolve_people,
)
from modules.notifications import get_user_contact, meeting_request_message, send_email
from modules.ranking import rank_slots

group_bp = Blueprint("group", __name__)
DURATIONS = [15, 30, 45, 60, 90, 120]


def _try_send(msg) -> bool:
    try:
        send_email(msg)
        return True
    except Exception:
        return False


def _people_from_form(conn, organizer_id: int, email_text: str) -> list[dict]:
    """Validate the pasted emails and return the other people as user records."""
    valid, invalid = parse_emails(email_text)
    if invalid:
        raise ValueError(f"These don't look like email addresses: {', '.join(invalid)}")
    if not valid:
        raise ValueError("Add at least one email address")
    if len(valid) > MAX_INVITEES:
        raise ValueError(f"You can invite up to {MAX_INVITEES} people")

    found, missing = resolve_people(conn, valid)
    if missing:
        raise ValueError(f"No Slotwise account for: {', '.join(missing)}")

    others = [p for p in found if p["id"] != organizer_id]
    if not others:
        raise ValueError("Add at least one other person")
    return others


@group_bp.route("/group")
@login_required
def group_page():
    user_id = session["user_id"]
    emails_text = request.args.get("emails", "")
    date_text = request.args.get("date", "")
    duration_text = request.args.get("duration", "60")
    title = request.args.get("title", "Group meeting").strip()[:150] or "Group meeting"

    conn = get_connection()
    try:
        settings = get_user_settings(conn, user_id)
        invitees, cells, ranked, error = [], [], [], None

        if emails_text and date_text:
            try:
                duration = int(duration_text)
                day = datetime.strptime(date_text, "%Y-%m-%d").date()
            except ValueError:
                error = "Choose a valid date and duration"
            else:
                if duration not in DURATIONS:
                    error = "Choose a valid duration"
                else:
                    try:
                        invitees = _people_from_form(conn, user_id, emails_text)
                    except ValueError as err:
                        error = str(err)

                    if not error:
                        people = [(user_id, settings["timezone"])] + [
                            (p["id"], p["timezone"]) for p in invitees
                        ]
                        cells = availability_heatmap(conn, people, day, duration, settings["timezone"])
                        for c in cells:
                            c["label"] = local_label(c["start"], settings["timezone"], settings["time_format"])
                        common = [(c["start"], c["end"]) for c in cells if c["all_free"]]
                        busy = [load_busy_time(conn, uid, day, tz) for uid, tz in people]
                        ranked = rank_slots(common, [tz for _, tz in people], busy)

        return render_template(
            "group.html",
            settings=settings,
            emails=emails_text,
            date=date_text,
            duration=duration_text,
            title=title,
            invitees=invitees,
            cells=cells,
            ranked=ranked,
            error=error,
            people_count=len(invitees) + 1,
        )
    finally:
        conn.close()


@group_bp.route("/group/create", methods=["POST"])
@login_required
def create_group_booking():
    user_id = session["user_id"]
    form = request.form
    title = form.get("title", "Group meeting").strip()[:150] or "Group meeting"
    back = {
        "emails": form.get("emails", ""),
        "date": form.get("date", ""),
        "duration": form.get("duration", "60"),
        "title": title,
    }

    try:
        start = datetime.fromisoformat(form["start"])
        duration = int(form["duration"])
    except (KeyError, ValueError):
        flash("Choose a valid time")
        return redirect(url_for("group.group_page", **back))

    if start <= datetime.now(timezone.utc).replace(tzinfo=None):
        flash("That time has already passed")
        return redirect(url_for("group.group_page", **back))

    conn = get_connection()
    try:
        settings = get_user_settings(conn, user_id)
        if duration not in DURATIONS:
            flash("Choose a valid duration")
            return redirect(url_for("group.group_page", **back))

        try:
            invitees = _people_from_form(conn, user_id, form.get("emails", ""))
            people = [(user_id, settings["timezone"])] + [(p["id"], p["timezone"]) for p in invitees]
            create_meeting(conn, user_id, title, duration, start, people)
        except ValueError as err:
            flash(str(err))
            return redirect(url_for("group.group_page", **back))

        organizer = get_user_contact(conn, user_id)
        dashboard_url = url_for("dashboard_page", _external=True)
        sent = 0
        for p in invitees:
            p_settings = get_user_settings(conn, p["id"])
            when = format_datetime(start, p["timezone"], p_settings["time_format"])
            if _try_send(meeting_request_message(
                p["email"], organizer["full_name"], title, when, dashboard_url,
            )):
                sent += 1

        message = f"Group request sent to {len(invitees)} people"
        if sent < len(invitees):
            message += f" ({len(invitees) - sent} email(s) could not be sent)"
        flash(message)
        return redirect(url_for("dashboard_page"))
    finally:
        conn.close()