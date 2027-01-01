from modules.bookings import compute_status


def test_all_accepted_confirms_meeting():
    assert compute_status(["accepted", "accepted"]) == "confirmed"


def test_any_decline_cancels_meeting():
    assert compute_status(["accepted", "declined"]) == "cancelled"


def test_waiting_or_proposed_stays_pending():
    assert compute_status(["accepted", "invited"]) == "pending"
    assert compute_status(["proposed_new_time"]) == "pending"