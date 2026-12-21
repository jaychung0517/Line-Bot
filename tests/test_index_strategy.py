import datetime as dt

import numpy as np
import pandas as pd

import index_strategy as ix


def series(n=900, seed=1):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.013, n)
    r[400:430] = -0.012                                   # 製造一段大跌與反彈
    r[430:470] = 0.01
    return pd.bdate_range("2015-01-01", periods=n).strftime("%Y-%m-%d"), 10000 * np.cumprod(1 + r)


def test_matches_research_combined_exposure():
    from research_index.strategies6 import combined_exposure
    for seed in (1, 2, 3):
        d, c = series(seed=seed)
        st = ix.compute(d, c)
        ref = combined_exposure(pd.DataFrame({"date": d, "taiex_close": c}), kind="dd", x=25, bottom_lever=2.0)
        assert np.allclose(st["expo"].to_numpy(), ref)
        assert np.allclose(st["w_50"] + 2 * st["w_l2"], st["expo"])


def test_cross_price_is_exact_boundary():
    d, c = series()
    st = ix.compute(d, c)
    e_prev = st["ema60"].iloc[-1]
    for mult in (1.02, 0.98):
        px = ix._cross_price(e_prev, 60, mult)
        a = 2 / 61
        assert np.isclose(px, mult * (a * px + (1 - a) * e_prev))


def test_messages_and_action():
    d, c = series()
    st = ix.compute(d, c)
    i = int(np.flatnonzero(np.abs(np.diff(st["expo"].to_numpy())) > 1e-9)[-1]) + 1
    status, action = ix.messages(st.iloc[: i + 1].reset_index(drop=True), "測試")
    assert "加權" in status and "資料：" in status and "👉" in status
    assert action is not None and "目標配置" in action and "原因" in action
    status2, action2 = ix.messages(st.iloc[: i + 2].reset_index(drop=True), "測試")
    if abs(st["expo"].iloc[i + 1] - st["expo"].iloc[i]) < 1e-9:
        assert action2 is None


def test_run_from_scanner_gating_and_dedupe(tmp_path):
    d, c = series()
    today = d[-1]
    sent = []
    loader = lambda t: (pd.DataFrame({"date": d, "close": c}), "測試")   # noqa: E731
    now = dt.datetime.fromisoformat(today + "T13:36:00")
    f = tmp_path / "sent.txt"
    send = lambda m: sent.append(m) or True                              # noqa: E731
    assert ix.run_from_scanner(send, now.replace(hour=11), loader=loader, sent_file=str(f)) == "非盤後時段，略過"
    assert ix.run_from_scanner(send, now, closure_reason=lambda t: "颱風", loader=loader, sent_file=str(f)) == "休市，略過"
    r = ix.run_from_scanner(send, now, loader=loader, sent_file=str(f))
    assert r.startswith("已發送") and len(sent) >= 1 and f.read_text() == today
    assert ix.run_from_scanner(send, now, loader=loader, sent_file=str(f)) == "今天已發送，略過"


def test_missing_today_close_is_reported(tmp_path):
    d, c = series()
    sent = []
    now = dt.datetime.fromisoformat(d[-1] + "T13:36:00") + dt.timedelta(days=1)
    while now.weekday() >= 5:
        now += dt.timedelta(days=1)
    r = ix.run_from_scanner(lambda m: sent.append(m) or True, now,
                            loader=lambda t: (pd.DataFrame({"date": d, "close": c}), "測試"),
                            sent_file=str(tmp_path / "s.txt"))
    assert r == "沒有今天收盤" and "今天未計算" in sent[0]


TAGS = {"B 出場", "買正2", "B 買回", "回前高", "底部停損", "底部成立", "跌滿25%", "EMA200"}
DYN = {"B 出場", "買正2", "B 買回", "底部成立", "EMA200"}


def test_triggers_have_tag_and_dyn():
    seen = set()
    for seed in (1, 2, 3):
        d, c = series(seed=seed)
        st = ix.compute(d, c)
        for k in range(300, len(st), 37):
            tr = ix.triggers(st.iloc[: k + 1])
            for t in tr:
                assert t["tag"] in TAGS
                assert t["dyn"] == (t["tag"] in DYN)
                seen.add(t["tag"])
            assert tr[0]["tag"] in {"B 出場", "買正2", "B 買回"}
    assert {"B 出場", "EMA200"} <= seen


def test_mis_quote_parses_fields(monkeypatch):
    import urllib.request

    class Opener:
        def open(self, *a, **k):
            return type("R", (), {"read": lambda self: b""})()

    body = {"msgArray": [{"z": "39880.12", "t": "13:15:05", "o": "39500", "h": "39950", "l": "39400",
                          "y": "39520.69", "d": "20261222"}]}
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(ix, "_get_json", lambda url, timeout=30, opener=None: body)
    q = ix.mis_quote()
    assert q == {"date": "2026-12-22", "time": "13:15:05", "close": 39880.12, "open": 39500.0, "high": 39950.0,
                 "low": 39400.0, "prev": 39520.69}
    assert ix.mis_today() == {"date": "2026-12-22", "close": 39880.12}


def test_mis_quote_dash_is_none(monkeypatch):
    import urllib.request

    class Opener:
        def open(self, *a, **k):
            return type("R", (), {"read": lambda self: b""})()

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(ix, "_get_json", lambda url, timeout=30, opener=None: {"msgArray": [{"z": "-", "d": "20261222"}]})
    monkeypatch.setattr(ix.time, "sleep", lambda s: None)
    assert ix.mis_quote() is None and ix.mis_today() is None
