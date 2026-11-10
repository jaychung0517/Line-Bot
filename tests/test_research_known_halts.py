"""Known documented trading halts should not be mistaken for missing data."""
from research_backtest.qa_known_events import flag_days


EVENTS = [
    {"stock_id":"2317", "first_date":"2025-07-30", "last_date":"2025-07-30"},
    {"stock_id":"2603", "first_date":"2022-09-07", "last_date":"2022-09-16"},
]


def test_known_halt_2317():
    r=flag_days("2317",{"2025-07-29","2025-07-30","2025-07-31"},{"2025-07-29","2025-07-31"},EVENTS)
    assert r["known_halt_dates"]==["2025-07-30"] and r["unexplained_dates"]==[]


def test_nonhalt_missing_still_flagged():
    r=flag_days("2603",{"2022-09-07","2022-09-08","2022-09-19","2022-09-20"},
                {"2022-09-19"},EVENTS)
    assert r["known_halt_dates"]==["2022-09-07","2022-09-08"]
    assert r["unexplained_dates"]==["2022-09-20"]
