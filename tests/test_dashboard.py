from datetime import datetime

from modules.dashboard import categorize_meetings

NOW = datetime(2027, 1, 4, 12, 0)


def meeting(meeting_id, status, start):
    return {"id": meeting_id, "title": f"Meeting {meeting_id}", "status": status, "start_at": start}


def test_pending_meeting_goes_to_pending():
    result = categorize_meetings([meeting(1, "pending", datetime(2027, 1, 5, 9))], NOW)
    assert [m["id"] for m in result["pending"]] == [1]


def test_future_confirmed_meeting_is_upcoming():
    result = categorize_meetings([meeting(2, "confirmed", datetime(2027, 1, 5, 9))], NOW)
    assert [m["id"] for m in result["upcoming"]] == [2]


def test_past_confirmed_meeting_is_past():
    result = categorize_meetings([meeting(3, "confirmed", datetime(2027, 1, 3, 9))], NOW)
    assert [m["id"] for m in result["past"]] == [3]


def test_cancelled_meeting_goes_to_cancelled():
    result = categorize_meetings([meeting(4, "cancelled", datetime(2027, 1, 5, 9))], NOW)
    assert [m["id"] for m in result["cancelled"]] == [4]