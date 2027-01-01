# Slotwise

![Tests](https://github.com/sriramdirect-hub/slotwise/actions/workflows/tests.yml/badge.svg)

Slotwise is an AI-assisted scheduling web app for professionals. Users set their weekly hours, days off, and personal busy times. They can then find times that work for one person or a group, request meetings, suggest new times, and set up recurring series. Every time is shown in the reader's own timezone.

## Screenshots

| Book with smart ranking | Group heatmap |
|---|---|
| ![Booking](docs/screenshots/book.png) | ![Group](docs/screenshots/group.png) |

| Dashboard | Calendar |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Calendar](docs/screenshots/calendar.png) |

## Features

- **Smart ranking:** open times are scored for fit, such as core hours and space around other commitments, with a plain-language reason for each score.
- **One-to-one and group booking:** a heatmap shows how many people are free at each time, for up to nine invitees.
- **Proposals:** invitees can suggest a different time, and everyone involved must be free at that time.
- **Recurring meetings:** daily or weekly series. Every occurrence is checked before anything is saved, and cancelling a series emails the invitees.
- **Reminders:** emails 24 hours and 1 hour before each confirmed meeting, sent once.
- **Public booking link:** share a link so others can request times with you.
- **Calendar:** a week, month, and day view, with downloads to Outlook, Google Calendar, and Apple Calendar.
- **Accounts:** remember me, profile editing, password change, and password reset by email.
- **Security:** hashed passwords, CSRF protection, login rate limiting, signed single-use reset links, and a token-protected reminder endpoint.
- **Accessibility:** keyboard focus rings, a skip link, screen-reader labels, reduced-motion support, and dark mode.
- **Free to run:** Flask, MySQL, Gmail SMTP, GitHub Actions, and free hosting.

## Tech stack

Python 3.13, Flask, MySQL 8, mysql-connector, Werkzeug password hashing, itsdangerous, FullCalendar, pytest, and GitHub Actions.

## Running it locally

1. Create and activate a virtual environment:
   ```powershell
   python -m venv venv
   venv\Scripts\activate
   ```
2. Install the packages:
   ```powershell
   pip install -r requirements.txt
   ```
3. Create two MySQL databases, `slotwise` and `slotwise_test`, and load `database/schema.sql` into each.
4. Create a `.env` file in the project folder with these names. Use your own values:
   ```
   SECRET_KEY=
   DB_HOST=localhost
   DB_USER=
   DB_PASSWORD=
   DB_NAME=slotwise
   DB_TEST_NAME=slotwise_test
   MAIL_USERNAME=
   MAIL_PASSWORD=
   REMINDER_TOKEN=
   APP_BASE_URL=http://127.0.0.1:5000
   ```
5. Start the app:
   ```powershell
   python app.py
   ```
   Open http://127.0.0.1:5000.

## Running the tests

```powershell
python -m pytest -v
```

The suite covers the scheduling engine, booking and proposal rules against a real MySQL database, the web routes, email content, security, and reminders. GitHub Actions runs the same suite on every push.

## Project layout

```
app.py              Flask routes and app setup
config.py           Settings and database connection
modules/            Scheduling, booking, ranking, notifications, reminders, security
templates/          Pages (Jinja2)
static/             Stylesheet and theme/picker script
database/schema.sql Tables for a fresh database
tests/              Automated tests
.github/workflows/  Test run and scheduled reminders
```

## Security notes

- Secrets live in `.env`, which is excluded from version control.
- Passwords are stored as salted hashes, never in plain text.
- Login attempts are limited per email address, which avoids locking out shared network addresses.
- Reset links are signed, expire after one hour, and stop working once the password changes.
- The reminder endpoint rejects any request without the secret token.

## Demo

A live demo is available at **[add your Render address]**. Sign up with your own email to try it, or use a demo account:

- Email: `[demo account email]`
- Password: `[demo account password]`

## Author

Sriram C. · [LinkedIn](https://www.linkedin.com/in/sriram-dev-7b4024457)