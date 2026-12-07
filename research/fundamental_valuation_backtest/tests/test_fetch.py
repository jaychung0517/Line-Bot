import json

import pandas as pd
import pytest

from research.fundamental_valuation_backtest.src import fetch as F


def body(status=200, data=None, msg="success"):
    return json.dumps({"status": status, "msg": msg, "data": data or []}).encode()


def test_classify_ok_empty_unavailable_quota():
    assert F.classify(200, body(data=[{"a": 1}])).status == "ok"
    assert F.classify(200, body()).status == "empty"
    r = F.classify(400, body(400, msg="Your level is free. Please update your user level."))
    assert r.status == "not_available"
    with pytest.raises(F.QuotaStop):
        F.classify(402, body(402, msg="Requests reach the upper limit."))
    with pytest.raises(F.QuotaStop):
        F.classify(429, b"")
    assert F.classify(500, b"<html>").status == "error"


def test_rate_limiter_rolling_window(tmp_path):
    t = [1000.0]
    slept = []

    def sleep(s):
        slept.append(s)
        t[0] += s

    lim = F.RateLimiter(tmp_path / "log.json", cap=3, deadline=1e9, clock=lambda: t[0], sleep=sleep)
    for _ in range(3):
        lim.acquire()
        t[0] += 1
    lim.acquire()                      # 第 4 次要等到第 1 次滿 3600 秒
    assert slept and t[0] >= 1000 + 3600
    # 持久化：新物件讀回同樣的紀錄
    lim2 = F.RateLimiter(tmp_path / "log.json", cap=3, deadline=1e9, clock=lambda: t[0], sleep=sleep)
    assert lim2.used_last_hour() == lim.used_last_hour()


def test_rate_limiter_stops_when_wait_exceeds_deadline(tmp_path):
    t = [0.0]
    lim = F.RateLimiter(tmp_path / "l.json", cap=1, deadline=100, clock=lambda: t[0], sleep=lambda s: None)
    lim.acquire()
    with pytest.raises(F.TimeBudgetStop):
        lim.acquire()


def test_ordinary_code_filter():
    assert F.is_ordinary_code("2330")
    for c in ("0050", "00679B", "9105", "2881A", "910322", "TAIEX"):
        assert not F.is_ordinary_code(c)


def test_fetch_ids_includes_delisted_excludes_financial_and_emerging():
    info = pd.DataFrame([
        {"stock_id": "2330", "type": "twse", "industry_category": "半導體業"},
        {"stock_id": "2881", "type": "twse", "industry_category": "金融保險業"},
        {"stock_id": "6000", "type": "emerging", "industry_category": "其他"},
        {"stock_id": "0050", "type": "twse", "industry_category": "ETF"},
    ])
    delist = pd.DataFrame([
        {"stock_id": "1234", "date": "2015-03-01"},
        {"stock_id": "4321", "date": "2008-03-01"},   # 回測開始前就下市
    ])
    cfg = {"fetch": {"delisted_since": "2010-01-01"}, "universe": {"exclude_financials": True}}
    assert F.fetch_ids(info, delist, cfg) == ["1234", "2330"]


class FakeFM:
    def __init__(self):
        self.calls = 0

    def get(self, *a):
        self.calls += 1
        return F.classify(200, body(data=[{"date": "2020-01-02", "x": 1}]))


def test_cache_skips_second_fetch(tmp_path):
    man = F.Manifest(tmp_path / "manifest.csv")
    fm = FakeFM()
    assert F.fetch_finmind(fm, man, tmp_path, "DS", "2330", "2005-01-01", "2026-12-04") == "ok"
    man2 = F.Manifest(tmp_path / "manifest.csv")
    assert F.fetch_finmind(fm, man2, tmp_path, "DS", "2330", "2005-01-01", "2026-12-04") == "cached"
    assert fm.calls == 1
    row = man2.rows[F.cache_name("DS", "2330", "2005-01-01", "2026-12-04")]
    assert len(row["sha256_file"]) == 64 and row["rows"] == "1"


def test_token_never_written(tmp_path, monkeypatch):
    monkeypatch.setenv("FINMIND_API_TOKEN", "SECRET-TOKEN-123")
    cfg = {"fetch": {"token_env": ["FINMIND_API_TOKEN"]}}
    assert F.get_token(cfg) == "SECRET-TOKEN-123"
    man = F.Manifest(tmp_path / "manifest.csv")
    F.fetch_finmind(FakeFM(), man, tmp_path, "DS", "1", None, None)
    for p in tmp_path.rglob("*"):
        if p.is_file():
            assert b"SECRET-TOKEN-123" not in p.read_bytes()
