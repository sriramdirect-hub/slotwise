from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from config import get_connection
from modules.auth import authenticate, get_user_settings, login_required
from modules.bookings import create_meeting
from modules.formatting import format_datetime
from modules.notifications import get_user_contact, meeting_request_message, send_email
from modules.public_booking import (
    get_host_by_slug,
    get_public_link,
    host_slots,
    set_public_slug,
    valid_timezone,
)

public_bp = Blueprint("public", __name__)
DURATIONS = [15, 30, 45, 60, 90, 120]


def _try_send(msg) -> bool:
    try:
        send_email(msg)
        return True
    except Exception:
        return False


def _now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _back_url(slug: str, back: dict) -> str:
    return url_for("public.public_page", slug=slug, **back)


@public_bp.route("/u/<slug>")
def public_page(slug):
    conn = get_connection()
    try:
        host = get_host_by_slug(conn, slug)
        if not host:
            abort(404)

        date_text = request.args.get("date", "")
        duration_text = request.args.get("duration", "30")
        tz_text = request.args.get("tz", "").strip() or host["timezone"]
        tz, ranked, error = host["timezone"], [], None

        try:
            tz = valid_timezone(tz_text)
        except ValueError:
            error = "Choose a valid timezone, such as Asia/Kolkata"

        if date_text and not error:
            try:
                day = datetime.strptime(date_text, "%Y-%m-%d").date()
                duration = int(duration_text)
                if duration not in DURATIONS:
                    raise ValueError
            except ValueError:
                error = "Choose a valid date and duration"
            else:
                ranked = host_slots(conn, host, day, duration)

        return render_template(
            "public.html",
            host=host,
            slug=slug,
            date=date_text,
            duration=duration_text,
            tz=tz,
            ranked=ranked,
            error=error,
        )
    finally:
        conn.close()


@public_bp.route("/u/<slug>/request", methods=["POST"])
def public_request(slug):
    conn = get_connection()
    try:
        host = get_host_by_slug(conn, slug)
        if not host:
            abort(404)

        form = request.form
        back = {
            "date": form.get("date", ""),
            "duration": form.get("duration", "30"),
            "tz": form.get("tz", host["timezone"]),
        }

        try:
            start = datetime.fromisoformat(form["start"])
            duration = int(form["duration"])
        except (KeyError, ValueError):
            flash("Choose a valid time")
            return redirect(_back_url(slug, back))

        if duration not in DURATIONS:
            flash("Choose a valid duration")
            return redirect(_back_url(slug, back))
        if start <= _now_utc():
            flash("That time has already passed")
            return redirect(_back_url(slug, back))

        visitor_id = authenticate(conn, form.get("email", "").strip(), form.get("password", ""))
        if not visitor_id:
            flash("Log in with your Slotwise account to request this time. New here? Create a free account first.")
            return redirect(_back_url(slug, back))
        if visitor_id == host["id"]:
            flash("You can't request a time with yourself")
            return redirect(_back_url(slug, back))

        visitor_settings = get_user_settings(conn, visitor_id)
        title = (form.get("title") or "Meeting").strip()[:150] or "Meeting"
        try:
            create_meeting(
                conn, visitor_id, title, duration, start,
                [(visitor_id, visitor_settings["timezone"]), (host["id"], host["timezone"])],
            )
        except ValueError as err:
            flash(str(err))
            return redirect(_back_url(slug, back))

        visitor = get_user_contact(conn, visitor_id)
        when = format_datetime(start, host["timezone"], host["time_format"])
        sent = _try_send(meeting_request_message(
            host["email"], visitor["full_name"], title, when,
            url_for("dashboard_page", _external=True),
        ))
        if sent:
            flash("Request sent. The host has been emailed and can accept or suggest another time.")
        else:
            flash("Request saved, but the host could not be emailed. Please tell them directly.")
        return redirect(_back_url(slug, back))
    finally:
        conn.close()


@public_bp.route("/public-link", methods=["GET", "POST"])
@login_required
def public_link_page():
    user_id = session["user_id"]
    conn = get_connection()
    try:
        if request.method == "POST":
            try:
                set_public_slug(conn, user_id, request.form.get("slug", ""))
                flash("Your public booking link is saved")
            except ValueError as err:
                flash(str(err))
            return redirect(url_for("public.public_link_page"))

        slug = get_public_link(conn, user_id)
        public_url = url_for("public.public_page", slug=slug, _external=True) if slug else None
        return render_template("public_link.html", slug=slug, public_url=public_url)
    finally:
        conn.close()