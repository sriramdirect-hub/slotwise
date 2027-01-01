import os
import smtplib
from email.message import EmailMessage
from html import escape

from dotenv import load_dotenv

load_dotenv()

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000").rstrip("/")

NAVY = "#1b2a41"
TEAL_DARK = "#1f7a6f"  # darker teal so white button text has strong contrast
MUTED = "#4a5568"      # readable grey on white
BG = "#f6f8fb"

RESPONSE_VERBS = {
    "accepted": "accepted",
    "declined": "declined",
    "proposed_new_time": "proposed a new time for",
}


def _html(preheader, heading, lines, button_label, button_url):
    paragraphs = "".join(
        f'<p style="margin:0 0 12px;font-size:16px;line-height:1.6;color:{NAVY};">{escape(line)}</p>'
        for line in lines
    )
    button = ""
    fallback = ""
    if button_label and button_url:
        button = (
            '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 0;">'
            '<tr><td style="border-radius:10px;background:' + TEAL_DARK + ';">'
            f'<a href="{escape(button_url)}" style="display:inline-block;min-height:44px;'
            'padding:12px 26px;font-size:16px;font-weight:600;line-height:20px;'
            'color:#ffffff;text-decoration:none;border-radius:10px;">'
            f'{escape(button_label)}</a></td></tr></table>'
        )
        fallback = (
            f'<p style="margin:24px 0 0;font-size:13px;color:{MUTED};">'
            'If the button does not work, copy this link into your browser:<br>'
            f'<a href="{escape(button_url)}" style="color:{TEAL_DARK};word-break:break-all;">'
            f'{escape(button_url)}</a></p>'
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{escape(heading)}</title></head>'
        f'<body style="margin:0;padding:0;background:{BG};font-family:Arial,Helvetica,sans-serif;">'
        f'<div style="display:none;max-height:0;overflow:hidden;">{escape(preheader)}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background:{BG};padding:32px 16px;">'
        '<tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;background:#ffffff;border-radius:14px;overflow:hidden;">'
        f'<tr><td style="background:{NAVY};padding:20px 28px;">'
        '<span style="color:#ffffff;font-size:20px;font-weight:700;letter-spacing:0.5px;">Slotwise</span>'
        '</td></tr>'
        '<tr><td style="padding:28px;">'
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{NAVY};">{escape(heading)}</h1>'
        f'{paragraphs}{button}{fallback}'
        '</td></tr>'
        f'<tr><td style="padding:16px 28px;background:{BG};font-size:12px;color:{MUTED};">'
        'You received this email because you use Slotwise. Times are shown in your own timezone.'
        '</td></tr></table></td></tr></table></body></html>'
    )


def _plain(heading, lines, button_label, button_url):
    parts = [heading, ""] + lines
    if button_label and button_url:
        parts += ["", f"{button_label}: {button_url}"]
    parts += ["", "Slotwise"]
    return "\n".join(parts)


def _build(to_address, subject, heading, preheader, lines, button_label=None, button_url=None):
    msg = EmailMessage()
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(_plain(heading, lines, button_label, button_url))
    msg.add_alternative(_html(preheader, heading, lines, button_label, button_url), subtype="html")
    return msg


def meeting_request_message(to_address: str, organizer_name: str, title: str,
                            when_text: str, action_url: str | None = None) -> EmailMessage:
    """Sent to an invitee when someone requests a meeting."""
    return _build(
        to_address,
        f"Meeting request: {title}",
        f"{organizer_name} wants to meet with you",
        f"Meeting request for {title}",
        [
            f"Meeting: {title}",
            f"When: {when_text}",
            "Open Slotwise to accept, decline, or propose a new time.",
        ],
        "Review request",
        action_url or f"{APP_BASE_URL}/dashboard",
    )


def meeting_response_message(to_address: str, responder_name: str, title: str, response: str,
                             when_text: str = "", meeting_url: str | None = None,
                             status: str | None = None) -> EmailMessage:
    """Sent to the organizer when an invitee responds."""
    if response not in RESPONSE_VERBS:
        raise ValueError(f"Unknown response: {response}")
    verb = RESPONSE_VERBS[response]
    lines = [f"Meeting: {title}"]
    if when_text:
        lines.append(f"When: {when_text}")
    lines.append(f"{responder_name} {verb} the invitation.")
    if status:
        lines.append(f"Current status: {status.capitalize()}")
    return _build(
        to_address,
        f"{responder_name} {verb} '{title}'",
        f"{responder_name} replied to your meeting",
        f"{responder_name} {verb} {title}",
        lines,
        "Open dashboard",
        meeting_url or f"{APP_BASE_URL}/dashboard",
    )


def meeting_receipt_message(to_address: str, organizer_name: str, title: str, response: str,
                            when_text: str = "", meeting_url: str | None = None,
                            status: str | None = None) -> EmailMessage:
    """Sent to the person who replied, as a record of their response."""
    if response not in RESPONSE_VERBS:
        raise ValueError(f"Unknown response: {response}")
    verb = RESPONSE_VERBS[response]
    lines = [f"Meeting: {title} with {organizer_name}"]
    if when_text:
        lines.append(f"When: {when_text}")
    lines.append(f"You {verb} this meeting.")
    if status:
        lines.append(f"Current status: {status.capitalize()}")
    return _build(
        to_address,
        f"Your reply: {title}",
        "Thanks, your reply is saved",
        f"You {verb} {title}",
        lines,
        "View dashboard",
        meeting_url or f"{APP_BASE_URL}/dashboard",
    )


def send_email(msg: EmailMessage) -> None:
    """Send one email through Gmail SMTP using the credentials in .env."""
    user = os.getenv("MAIL_USERNAME")
    password = os.getenv("MAIL_PASSWORD")
    if not user or not password:
        raise RuntimeError("MAIL_USERNAME and MAIL_PASSWORD must be set in .env")

    msg["From"] = user
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)


def get_user_contact(conn, user_id: int) -> dict:
    """Return the name and email for one user."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT full_name, email FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()
    finally:
        cur.close()