"""正式掃描器的休市判斷：資料取自證交所 115、116 年市場開休市日期公告（節錄）。"""
import datetime as dt

import pytest

import pattern_scanner_stage1_integrated as scanner

TABLES = {
    2026: [
        ["2026-01-02", "國曆新年開始交易日", "國曆新年開始交易。"],
        ["2026-02-11", "農曆春節前最後交易日", "農曆春節前最後交易。"],
        ["2026-02-12", "市場無交易，僅辦理結算交割作業", ""],
        ["2026-10-26", "臺灣光復暨金門古寧頭大捷紀念日",
         "臺灣光復暨金門古寧頭大捷紀念日為10月25日適逢星期日，於10月26日（星期一）補假。"],
        ["2026-12-25", "行憲紀念日", "依規定放假1日。"],
    ],
    2027: [
        ["2027-01-01", "中華民國開國紀念日", "依規定放假1日。"],
        ["2027-01-04", "國曆新年開始交易日", "國曆新年開始交易。"],
        ["2027-02-01", "農曆春節前最後交易日", "農曆春節前最後交易。 2月2日及2月3日市場無交易，僅辦理結算交割作業。 "],
        ["2027-02-02", "市場無交易，僅辦理結算交割作業。", ""],
        ["2027-02-04", "農曆除夕及春節", "依規定於2月4日至2月10日放假7日。"],
        ["2027-02-11", "農曆春節後開始交易日", "農曆春節後開始交易。"],
        ["2027-12-24", "行憲紀念日", "行憲紀念日為12月25日適逢星期六，於12月24日（星期五）補假1日。"],
    ],
}


class FakeResponse:
    def __init__(self, obj):
        self.obj = obj

    def raise_for_status(self):
        pass

    def json(self):
        return self.obj


@pytest.fixture
def twse(monkeypatch):
    """模擬證交所：帶 date=YYYY0101 回該年；不帶年份時回明年（12 月時證交所實際就是這樣）。"""
    calls = []

    def get(url, params=None, **kwargs):
        calls.append(dict(params or {}))
        date = str((params or {}).get("date", ""))
        year = int(date[:4]) if date else 2027
        return FakeResponse({"stat": "ok", "data": TABLES.get(year, [])})

    monkeypatch.setattr(scanner.requests, "get", get)
    return calls


def at(y, m, d):
    return dt.datetime(y, m, d, 13, 35, tzinfo=dt.timezone(dt.timedelta(hours=8)))


def test_last_trading_day_before_lunar_new_year_is_open(twse):
    # 說明寫「2月2日及2月3日市場無交易」，但 2/1 本身是最後交易日，要照常掃描
    assert scanner.get_market_closure_reason(at(2027, 2, 1)) is None
    assert scanner.get_market_closure_reason(at(2026, 2, 11)) is None


def test_december_holiday_uses_this_years_table(twse):
    assert scanner.get_market_closure_reason(at(2026, 12, 25)) == "行憲紀念日"
    assert twse[-1].get("date") == "20260101"


def test_closed_and_open_days(twse):
    assert scanner.get_market_closure_reason(at(2027, 2, 2)).startswith("市場無交易")
    assert scanner.get_market_closure_reason(at(2027, 2, 4)) == "農曆除夕及春節"
    assert scanner.get_market_closure_reason(at(2027, 12, 24)) == "行憲紀念日"
    assert scanner.get_market_closure_reason(at(2026, 10, 26)) == "臺灣光復暨金門古寧頭大捷紀念日"
    assert scanner.get_market_closure_reason(at(2027, 1, 4)) is None
    assert scanner.get_market_closure_reason(at(2027, 2, 11)) is None
    assert scanner.get_market_closure_reason(at(2026, 12, 24)) is None
    assert scanner.get_market_closure_reason(at(2026, 12, 26)) == "週末休市"


def test_calendar_failure_is_not_a_closure(monkeypatch):
    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(scanner.requests, "get", boom)
    assert scanner.get_market_closure_reason(at(2026, 12, 25)) is None
