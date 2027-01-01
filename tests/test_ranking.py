from datetime import datetime

from modules.ranking import rank_slots

IST = "Asia/Kolkata"


def utc(hour, minute=0):
    return datetime(2027, 3, 1, hour, minute)


def test_core_hours_slot_ranks_first():
    slots = [(utc(13, 0), utc(13, 30)), (utc(4, 30), utc(5, 0))]  # 18:30 IST, then 10:00 IST
    ranked = rank_slots(slots, [IST], [])
    assert ranked[0]["start"] == utc(4, 30)
    assert ranked[0]["best"] is True
    assert ranked[1]["best"] is False


def test_slot_next_to_a_commitment_ranks_lower():
    busy = [(utc(4, 0), utc(4, 20))]  # ends 09:50 IST
    slots = [(utc(4, 30), utc(5, 0)), (utc(5, 30), utc(6, 0))]  # 10:00 IST, then 11:00 IST
    ranked = rank_slots(slots, [IST], [busy])
    assert ranked[0]["start"] == utc(5, 30)


def test_reasons_explain_the_score():
    ranked = rank_slots([(utc(4, 30), utc(5, 0))], [IST], [])
    assert "Inside core hours for everyone" in ranked[0]["reasons"]
    assert "Clear time before and after" in ranked[0]["reasons"]


def test_empty_input_returns_empty_list():
    assert rank_slots([], [IST], []) == []


def test_scores_stay_within_bounds():
    busy = [(utc(4, 0), utc(4, 25))]
    ranked = rank_slots([(utc(4, 30), utc(5, 0))], [IST, "America/New_York"], [busy])
    for item in ranked:
        assert 0 <= item["score"] <= 100