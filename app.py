import math
import os
from datetime import datetime, timedelta, timezone

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect

from config import Config, get_connection
from modules.auth import (
    authenticate,
    create_user,
    get_user_settings,
    login_required,
    set_time_format,
)
from modules.availability import (
    WEEKDAYS,
    add_busy_block,
    add_day_off,
    add_rule,
    delete_busy_block,
    delete_override,
    delete_rule,
    find_common_slots_for_day,
    get_busy_blocks,
    get_overrides,
    get_rules,
    load_busy_time,
)
from modules.bookings import (
    create_meeting,
    decide_proposal,
    find_user_by_email,
    get_invite,
    pending_invites,
    propose_new_time,
    proposals_for_organizer,
    respond_to_meeting,
)
from modules.calendar_events import build_events, get_meeting_for_user
from modules.contacts import get_contacts
from modules.dashboard import dashboard
from modules.formatting import format_clock, format_datetime
from modules.group_routes import group_bp
from modules.ics_export import build_ics
from modules.notifications import (
    get_user_contact,
    meeting_receipt_message,
    meeting_request_message,
    meeting_response_message,
    send_email,
)
from modules.password_reset import read_reset_token, request_password_reset, reset_password
from modules.preferences import BUFFER_CHOICES, get_buffer_minutes, set_buffer_minutes
from modules.profile import change_password, get_profile, get_stats, update_profile
from modules.public_routes import public_bp
from modules.ranking import rank_slots
from modules.rate_limit import limiter, login_key
from modules.recurring import series_invites
from modules.recurring_routes import recurring_bp
from modules.reminder_routes import reminder_bp

DURATIONS = [15, 30, 45, 60, 90, 120]
REMEMBER_DAYS = 30


def try_send(msg) -> bool:
    """Send an email. A booking still succeeds if the email fails."""
    try:
        send_email(msg)
        return True
    except Exception:
        return False


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = Config.SECRET_KEY
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=REMEMBER_DAYS)
    CSRFProtect(app)
    app.jinja_env.filters["local"] = format_datetime  # usage: value|local(tz, fmt)
    app.jinja_env.filters["hhmm"] = format_clock      # usage: value|hhmm(fmt)

    def _contacts_for_templates():
        if "user_id" not in session:
            return []
        conn = get_connection()
        try:
            return get_contacts(conn, session["user_id"])
        finally:
            conn.close()

    app.jinja_env.globals["contacts"] = _contacts_for_templates

    @app.route("/")
    def home():
        if "user_id" in session:
            return redirect(url_for("dashboard_page"))
        return redirect(url_for("login"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            conn = get_connection()
            try:
                user_id = create_user(
                    conn,
                    request.form["full_name"].strip(),
                    request.form["email"].strip(),
                    request.form["password"],
                    request.form["timezone"].strip(),
                )
                session.clear()
                session["user_id"] = user_id
                return redirect(url_for("dashboard_page"))
            except ValueError as err:
                flash(str(err))
            finally:
                conn.close()
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip()
            key = login_key(email)
            now = datetime.now(timezone.utc).replace(tzinfo=None)

            wait = limiter.retry_after(key, now)
            if wait:
                minutes = max(1, math.ceil(wait.total_seconds() / 60))
                flash(f"Too many failed attempts. Try again in {minutes} minute(s), or reset your password.")
                return render_template("login.html"), 429

            conn = get_connection()
            try:
                user_id = authenticate(conn, email, request.form.get("password", ""))
            finally:
                conn.close()

            if user_id:
                limiter.record_success(key)
                remember = request.form.get("remember") == "on"
                session.clear()
                session.permanent = remember
                session["user_id"] = user_id
                return redirect(url_for("dashboard_page"))

            limiter.record_failure(key, now)
            flash("Invalid email or password")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/forgot", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            conn = get_connection()
            try:
                request_password_reset(
                    conn,
                    request.form.get("email", ""),
                    app.config["SECRET_KEY"],
                    link_for=lambda t: url_for("reset_password_page", token=t, _external=True),
                    sender=send_email,
                )
            finally:
                conn.close()
            # Same message whether or not the account exists
            flash("If an account exists for that email, a reset link is on its way. "
                  "Check your inbox and spam folder.")
            return redirect(url_for("login"))
        return render_template("forgot.html")

    @app.route("/reset/<token>", methods=["GET", "POST"])
    def reset_password_page(token):
        if read_reset_token(app.config["SECRET_KEY"], token) is None:
            flash("This reset link is invalid or has expired. Request a new one.")
            return render_template("reset.html", token=token, valid=False)

        if request.method == "POST":
            conn = get_connection()
            try:
                reset_password(
                    conn,
                    app.config["SECRET_KEY"],
                    token,
                    request.form.get("new_password", ""),
                    request.form.get("confirm_password", ""),
                )
                flash("Password updated. Log in with your new password.")
                return redirect(url_for("login"))
            except ValueError as err:
                flash(str(err))
            finally:
                conn.close()
        return render_template("reset.html", token=token, valid=True)

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile_page():
        user_id = session["user_id"]
        conn = get_connection()
        try:
            if request.method == "POST":
                action = request.form.get("action")
                try:
                    if action == "details":
                        update_profile(conn, user_id,
                                       request.form.get("full_name", ""),
                                       request.form.get("timezone", ""))
                        flash("Profile updated")
                    elif action == "password":
                        change_password(conn, user_id,
                                        request.form.get("current_password", ""),
                                        request.form.get("new_password", ""),
                                        request.form.get("confirm_password", ""))
                        flash("Password changed")
                    else:
                        flash("Unknown action")
                except ValueError as err:
                    flash(str(err))
                return redirect(url_for("profile_page"))

            profile = get_profile(conn, user_id)
            stats = get_stats(conn, user_id)
            slug = profile["public_slug"]
            public_url = url_for("public.public_page", slug=slug, _external=True) if slug else None
            return render_template("profile.html", profile=profile, stats=stats, public_url=public_url)
        finally:
            conn.close()

    @app.route("/dashboard")
    @login_required
    def dashboard_page():
        user_id = session["user_id"]
        conn = get_connection()
        try:
            settings = get_user_settings(conn, user_id)
            data = dashboard(conn, user_id)
            series_list = series_invites(conn, user_id)
            series_meeting_ids = {mid for s in series_list for mid in s["meeting_ids"]}
            invites = [i for i in pending_invites(conn, user_id) if i["id"] not in series_meeting_ids]
            proposals = proposals_for_organizer(conn, user_id)
        finally:
            conn.close()
        return render_template(
            "dashboard.html",
            data=data,
            invites=invites,
            series_invites=series_list,
            proposals=proposals,
            tz=settings["timezone"],
            fmt=settings["time_format"],
        )

    @app.route("/calendar")
    @login_required
    def calendar_page():
        conn = get_connection()
        try:
            settings = get_user_settings(conn, session["user_id"])
        finally:
            conn.close()
        return render_template("calendar.html", fmt=settings["time_format"])

    @app.route("/calendar/events")
    @login_required
    def calendar_events():
        user_id = session["user_id"]
        conn = get_connection()
        try:
            settings = get_user_settings(conn, user_id)
            events = build_events(conn, user_id, settings["timezone"])
        finally:
            conn.close()
        return jsonify(events)

    @app.route("/meetings/<int:meeting_id>/ics")
    @login_required
    def meeting_ics(meeting_id):
        conn = get_connection()
        try:
            meeting = get_meeting_for_user(conn, meeting_id, session["user_id"])
            if not meeting or meeting["status"] != "confirmed":
                abort(404)
            organizer = get_user_contact(conn, meeting["organizer_id"])
        finally:
            conn.close()

        body = build_ics(
            meeting["id"], meeting["title"], meeting["start_at"], meeting["end_at"],
            organizer["full_name"],
        )
        return Response(
            body,
            mimetype="text/calendar",
            headers={"Content-Disposition": f'attachment; filename="slotwise-meeting-{meeting_id}.ics"'},
        )

    @app.route("/settings", methods=["GET", "POST"])
    @login_required
    def settings_page():
        user_id = session["user_id"]
        conn = get_connection()
        try:
            if request.method == "POST":
                try:
                    set_time_format(conn, user_id, request.form["time_format"])
                    set_buffer_minutes(conn, user_id, int(request.form.get("buffer_minutes", 0)))
                    flash("Time format updated. Buffer saved.")
                except (ValueError, KeyError):
                    flash("Choose a valid time format and buffer")
                return redirect(url_for("settings_page"))

            settings = get_user_settings(conn, user_id)
            return render_template(
                "settings.html",
                settings=settings,
                buffer=get_buffer_minutes(conn, user_id),
                choices=BUFFER_CHOICES,
            )
        finally:
            conn.close()

    @app.route("/availability", methods=["GET", "POST"])
    @login_required
    def availability_page():
        user_id = session["user_id"]
        conn = get_connection()
        try:
            settings = get_user_settings(conn, user_id)
            tz = settings["timezone"]

            if request.method == "POST":
                action = request.form.get("action")
                try:
                    if action == "add_rule":
                        add_rule(conn, user_id, int(request.form["weekday"]),
                                 request.form["start"], request.form["end"])
                        flash("Working hours added")
                    elif action == "delete_rule":
                        delete_rule(conn, user_id, int(request.form["id"]))
                        flash("Working hours removed")
                    elif action == "add_day_off":
                        add_day_off(conn, user_id, request.form["day"])
                        flash("Day off added")
                    elif action == "delete_override":
                        delete_override(conn, user_id, int(request.form["id"]))
                        flash("Day off removed")
                    elif action == "add_busy":
                        add_busy_block(conn, user_id, request.form["start"], request.form["end"],
                                       request.form.get("label", "").strip(), tz)
                        flash("Busy time added")
                    elif action == "delete_busy":
                        delete_busy_block(conn, user_id, int(request.form["id"]))
                        flash("Busy time removed")
                except ValueError as err:
                    flash(str(err))
                return redirect(url_for("availability_page"))

            return render_template(
                "availability.html",
                weekdays=WEEKDAYS,
                rules=get_rules(conn, user_id),
                overrides=get_overrides(conn, user_id),
                busy=get_busy_blocks(conn, user_id),
                tz=tz,
                fmt=settings["time_format"],
            )
        finally:
            conn.close()

    @app.route("/book")
    @login_required
    def book_page():
        user_id = session["user_id"]
        email = request.args.get("email", "").strip().lower()
        date_text = request.args.get("date", "")
        duration_text = request.args.get("duration", "30")
        title = request.args.get("title", "Meeting").strip()[:150] or "Meeting"

        conn = get_connection()
        try:
            settings = get_user_settings(conn, user_id)
            invitee, ranked, error = None, [], None

            if email and date_text:
                try:
                    duration = int(duration_text)
                    day = datetime.strptime(date_text, "%Y-%m-%d").date()
                    if duration not in DURATIONS:
                        raise ValueError
                except ValueError:
                    error = "Choose a valid date and duration"
                else:
                    invitee = find_user_by_email(conn, email)
                    if not invitee:
                        error = "No Slotwise account uses that email"
                    elif invitee["id"] == user_id:
                        error = "You can't book a meeting with yourself"
                    else:
                        people = [
                            (user_id, settings["timezone"]),
                            (invitee["id"], invitee["timezone"]),
                        ]
                        slots = find_common_slots_for_day(conn, people, day, duration)
                        busy_me = load_busy_time(conn, user_id, day, settings["timezone"])
                        busy_them = load_busy_time(conn, invitee["id"], day, invitee["timezone"])
                        ranked = rank_slots(
                            slots,
                            [settings["timezone"], invitee["timezone"]],
                            [busy_me, busy_them],
                        )

            return render_template(
                "book.html",
                settings=settings,
                email=email,
                date=date_text,
                duration=duration_text,
                title=title,
                invitee=invitee,
                ranked=ranked,
                error=error,
            )
        finally:
            conn.close()

    @app.route("/book/create", methods=["POST"])
    @login_required
    def create_booking():
        user_id = session["user_id"]
        form = request.form
        conn = get_connection()
        try:
            settings = get_user_settings(conn, user_id)
            invitee = find_user_by_email(conn, form["email"].strip().lower())
            title = form.get("title", "Meeting").strip()[:150] or "Meeting"
            back = {"email": form["email"], "date": form["date"],
                    "duration": form["duration"], "title": title}

            if not invitee:
                flash("No Slotwise account uses that email")
                return redirect(url_for("book_page", **back))

            start = datetime.fromisoformat(form["start"])
            duration = int(form["duration"])
            if start <= datetime.now(timezone.utc).replace(tzinfo=None):
                flash("That time has already passed")
                return redirect(url_for("book_page", **back))

            try:
                create_meeting(
                    conn, user_id, title, duration, start,
                    [(user_id, settings["timezone"]), (invitee["id"], invitee["timezone"])],
                )
            except ValueError as err:
                flash(str(err))
                return redirect(url_for("book_page", **back))

            organizer = get_user_contact(conn, user_id)
            invitee_settings = get_user_settings(conn, invitee["id"])
            when = format_datetime(start, invitee_settings["timezone"], invitee_settings["time_format"])
            sent = try_send(meeting_request_message(
                invitee["email"], organizer["full_name"], title, when,
                url_for("dashboard_page", _external=True),
            ))

            flash("Meeting request sent" if sent else "Meeting request saved, but the email could not be sent")
            return redirect(url_for("dashboard_page"))
        finally:
            conn.close()

    @app.route("/meetings/<int:meeting_id>/respond", methods=["POST"])
    @login_required
    def respond_meeting(meeting_id):
        user_id = session["user_id"]
        response = request.form.get("response", "")
        if response not in ("accepted", "declined"):
            flash("Invalid response")
            return redirect(url_for("dashboard_page"))

        conn = get_connection()
        try:
            meeting = get_invite(conn, meeting_id, user_id)
            if not meeting:
                flash("This request is no longer waiting for your reply")
                return redirect(url_for("dashboard_page"))

            status = respond_to_meeting(conn, meeting_id, user_id, response)

            me = get_user_contact(conn, user_id)
            organizer = get_user_contact(conn, meeting["organizer_id"])
            organizer_settings = get_user_settings(conn, meeting["organizer_id"])
            my_settings = get_user_settings(conn, user_id)
            dashboard_url = url_for("dashboard_page", _external=True)

            organizer_when = format_datetime(
                meeting["start_at"], organizer_settings["timezone"], organizer_settings["time_format"])
            my_when = format_datetime(
                meeting["start_at"], my_settings["timezone"], my_settings["time_format"])

            try_send(meeting_response_message(
                organizer["email"], me["full_name"], meeting["title"], response,
                organizer_when, dashboard_url, status,
            ))
            try_send(meeting_receipt_message(
                me["email"], organizer["full_name"], meeting["title"], response,
                my_when, dashboard_url, status,
            ))

            verb = "accepted" if response == "accepted" else "declined"
            flash(f"You {verb} the meeting. Status: {status}")
            return redirect(url_for("dashboard_page"))
        finally:
            conn.close()

    @app.route("/meetings/<int:meeting_id>/propose", methods=["POST"])
    @login_required
    def propose_meeting(meeting_id):
        user_id = session["user_id"]
        conn = get_connection()
        try:
            meeting = get_invite(conn, meeting_id, user_id)
            if not meeting:
                flash("This request can no longer be changed")
                return redirect(url_for("dashboard_page"))

            settings = get_user_settings(conn, user_id)
            try:
                new_start, _new_end = propose_new_time(
                    conn, meeting_id, user_id,
                    request.form.get("new_start", ""), settings["timezone"],
                )
            except ValueError as err:
                flash(str(err))
                return redirect(url_for("dashboard_page"))

            me = get_user_contact(conn, user_id)
            organizer = get_user_contact(conn, meeting["organizer_id"])
            organizer_settings = get_user_settings(conn, meeting["organizer_id"])
            when = format_datetime(new_start, organizer_settings["timezone"], organizer_settings["time_format"])

            try_send(meeting_response_message(
                organizer["email"], me["full_name"], meeting["title"], "proposed_new_time",
                when, url_for("dashboard_page", _external=True), "pending",
            ))

            flash("New time sent. The organizer has been notified.")
            return redirect(url_for("dashboard_page"))
        finally:
            conn.close()

    @app.route("/meetings/<int:meeting_id>/proposal", methods=["POST"])
    @login_required
    def decide_meeting_proposal(meeting_id):
        user_id = session["user_id"]
        decision = request.form.get("decision", "")
        conn = get_connection()
        try:
            try:
                result = decide_proposal(conn, meeting_id, user_id, decision)
            except ValueError as err:
                flash(str(err))
                return redirect(url_for("dashboard_page"))

            organizer = get_user_contact(conn, user_id)
            invitee = get_user_contact(conn, result["invitee_id"])
            invitee_settings = get_user_settings(conn, result["invitee_id"])
            dashboard_url = url_for("dashboard_page", _external=True)

            if decision == "accept":
                when = format_datetime(result["start"], invitee_settings["timezone"],
                                       invitee_settings["time_format"])
                try_send(meeting_response_message(
                    invitee["email"], organizer["full_name"], result["title"], "accepted",
                    when, dashboard_url, result["status"],
                ))
                flash(f"New time accepted. Status: {result['status']}")
            else:
                when = format_datetime(result["original_start"], invitee_settings["timezone"],
                                       invitee_settings["time_format"])
                try_send(meeting_response_message(
                    invitee["email"], organizer["full_name"], result["title"], "declined",
                    when, dashboard_url, result["status"],
                ))
                flash("Proposal declined. The invitee can accept the original time or suggest another.")

            return redirect(url_for("dashboard_page"))
        finally:
            conn.close()

    @app.route("/sw.js")
    def service_worker():
        response = app.send_static_file("sw.js")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response
    
    app.register_blueprint(group_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(recurring_bp)
    app.register_blueprint(reminder_bp)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)