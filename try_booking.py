from datetime import datetime

from config import get_connection
from modules.bookings import create_meeting, respond_to_meeting

conn = get_connection(test=True)

# Monday 4 Jan 2027, 10:00 IST = 04:30 UTC
ALICE_ID, BOB_ID = 1, 2
start = datetime(2027, 1, 4, 4, 30)

meeting_id = create_meeting(
    conn, ALICE_ID, "Project sync", 30, start,
    people=[(ALICE_ID, "Asia/Kolkata"), (BOB_ID, "Asia/Kolkata")],
)
print("Created meeting", meeting_id)

status = respond_to_meeting(conn, meeting_id, BOB_ID, "accepted")
print("Bob accepts ->", status)

conn.close()