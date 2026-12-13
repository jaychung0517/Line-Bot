import json

import numpy as np
import pandas as pd

from research_v2.shadow.laoyu_track import (ROUND_TRIP, load_records, simulate, track_laoyu, variant_stats,
                                            weekly_lines)
from research_v2.shadow.rules import frames_to_panel
from research_v2.shadow.testkit import dates

# 訊號日 i=0：進場 90、停損 80、目標 120、1R 20（使用者範例）
E, S, T, R = 90.0, 80.0, 120.0, 20.0


def arrays(closes, lows=None, highs=None, opens=None):
    c = np.array(closes, float)
    o = np.array(opens if opens is not None else np.r_[c[0], c[:-1]], float)
    h = np.array(highs if highs is not None else np.maximum(o, c) + 0.5, float)
    lo = np.array(lows if lows is not None else np.minimum(o, c) - 0.5, float)
    A = np.full(len(c), 2.0)
    ema = {n: pd.Series(c).ewm(span=n, adjust=False).mean().to_numpy() for n in (5, 10, 20)}
    return o, h, lo, c, A, ema


def test_stop_first_all_variants_same():
    o, h, lo, c, A, ema = arrays([90, 88, 84, 79, 85])
    r = simulate(o, h, lo, c, A, ema, 0, E, S, T, R)
    assert r["phase"] == "STOP"
    assert {v[0] for v in r["variants"].values()} == {"CLOSED"}
    assert {v[1][0][1] for v in r["variants"].values()} == {S}


def test_target_then_variants():
    closes = [90, 100, 110, 119, 121, 130, 135, 141, 138, 132, 128, 125, 124, 123, 122]
    o, h, lo, c, A, ema = arrays(closes)
    r = simulate(o, h, lo, c, A, ema, 0, E, S, T, R)
    assert r["phase"] == "TARGET" and r["target_j"] == 4
    v = r["variants"]
    assert v["ALL1"] == ("CLOSED", [(1.0, T)], 4, "TARGET")
    assert v["T2R"][1] == [(0.5, T), (0.5, 140.0)] and v["T2R"][3] == "T2R"    # 右紅圈 100＋2R
    assert v["EMA5"][3] == "EMA5" and v["EMA5"][2] < v["EMA10"][2] and v["EMA20"][0] == "OPEN"   # 均線越長抱越久
    for k in ("EMA5", "LOW3", "ATR"):
        st, sells, j, why = v[k]
        assert st == "CLOSED" and sells[0] == (0.5, T) and sells[1][1] == o[j]   # 收盤觸發 → 隔天開盤賣


def test_breakeven_starts_day_after_target():
    #           i   1    2    3(達標後當天跌回)  4      5
    closes = [90, 110, 119, 95, 96, 70]
    lows = [89, 105, 115, 89.0, 95, 69]
    highs = [91, 111, 121, 122, 97, 97]
    o, h, lo, c, A, ema = arrays(closes, lows, highs)
    r = simulate(o, h, lo, c, A, ema, 0, E, S, T, R)
    assert r["target_j"] == 2
    st, sells, j, why = r["variants"]["T2R"]
    assert why == "BREAKEVEN" and j == 3 and abs(sells[1][1] - min(o[3], E * (1 + ROUND_TRIP))) < 1e-9


def test_pending_open_and_no_entry():
    o, h, lo, c, A, ema = arrays([90])
    assert simulate(o, h, lo, c, A, ema, 0, E, S, T, R)["phase"] == "PENDING"
    o, h, lo, c, A, ema = arrays([90, 95, 97])
    r = simulate(o, h, lo, c, A, ema, 0, E, S, T, R)
    assert r["phase"] == "OPEN" and r["variants"]["EMA10"][0] == "OPEN"
    o, h, lo, c, A, ema = arrays([90, 85], opens=[90, 79])
    assert simulate(o, h, lo, c, A, ema, 0, E, S, T, R, entry_mode="open")["phase"] == "NO_ENTRY"


def _write(folder, day, recs):
    folder.mkdir(exist_ok=True)
    lines = [json.dumps({"_type": "run", "trade_date": day})] + [json.dumps(r, ensure_ascii=False) for r in recs]
    (folder / f"laoyu_{day}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_load_and_track(tmp_path):
    d = dates(30)
    closes = np.r_[np.full(10, 90.0), np.linspace(92, 130, 20)]
    df = pd.DataFrame({"Open": closes, "High": closes + 1, "Low": closes - 1, "Close": closes, "Volume": 2e6}, index=d)
    day = d[9].strftime("%Y-%m-%d")
    rec = dict(pattern="std", stock_code="1234", stock_name="測試", signal_date=day, status="close-confirmed",
               entry=90.0, stop=80.0, target_1to1=120.0, one_r=20.0, rr=3.0, right_high=100.0, pause_type="red_wick")
    _write(tmp_path / "ly", day, [rec, {**rec, "status": "intraday-provisional", "pattern": "ict"}])
    rc = load_records(tmp_path / "ly")
    assert len(rc) == 1 and rc.iloc[0]["code"] == "1234"
    pos = track_laoyu(rc, frames_to_panel({"1234.TW": df}))
    assert list(pos["entry_mode"]) == ["close", "open"]
    assert set(pos["phase"]) == {"TARGET"} and pos.iloc[0]["ret_ALL1"] > 30
    st = dict((v, n) for v, n, _, _ in variant_stats(pos, "std"))
    assert st["ALL1"] == 1
    txt = "\n".join(weekly_lines(pos, day, day))
    assert "・標準破底翻" in txt and "本週新增 1" in txt and "一比一全出" in txt
    assert track_laoyu(load_records(tmp_path / "none"), pd.DataFrame()).empty


def test_run_integration(tmp_path):
    from research_v2.shadow.run import run
    from research_v2.shadow.test_run import Fake
    f = Fake()
    day = f.d[-20].strftime("%Y-%m-%d")
    c = float(f.data["frames"]["2002.TW"]["Close"].iloc[-20])
    rec = dict(pattern="ict", stock_code="2002", stock_name="測試二", signal_date=day, status="close-confirmed",
               entry=c, stop=c - 5, target_1to1=c + 10, one_r=7.5, rr=2.0, right_high=c + 2.5, pause_type="engulf")
    _write(tmp_path / "ly", day, [rec])
    out = tmp_path / "out"
    run(f, out, backfill_from=f.d[-3].strftime("%Y-%m-%d"), laoyu_dir=tmp_path / "ly")
    ext = pd.read_csv(out / "ext_positions.csv", dtype={"code": str})
    assert "主程式｜ICT破底翻" in set(ext["source"])
    lp = pd.read_csv(out / "laoyu_positions.csv", dtype={"code": str})
    assert len(lp) == 2 and set(lp["phase"]) == {"OPEN"}          # 價格持平 30：沒停損也沒達標
    assert "老余破底翻" in (out / "summary.md").read_text(encoding="utf-8")


def test_weekly_report_has_laoyu_section(tmp_path):
    import shadow_notify as sn
    test_run_integration(tmp_path)
    out = tmp_path / "out"
    w = sn.week_id(pd.Timestamp(pd.read_csv(out / "laoyu_positions.csv")["date"].iloc[0]).date())
    txt = sn.weekly_text(out, w, "2099-01-01", "LINK")
    assert "【老余破底翻】" in txt and "・ICT破底翻" in txt
    html = sn.weekly_html(out, w)
    assert "四、老余破底翻" in html and "五、最近 10 次掃描" in html


def test_combo_split_in_reports(tmp_path):
    import shadow_notify as sn
    from research_v2.shadow.laoyu_track import summary_lines
    d = dates(30)
    closes = np.r_[np.full(10, 90.0), np.linspace(92, 130, 20)]
    df = pd.DataFrame({"Open": closes, "High": closes + 1, "Low": closes - 1, "Close": closes, "Volume": 2e6}, index=d)
    day = d[9].strftime("%Y-%m-%d")
    base = dict(pattern="std", stock_name="測試", signal_date=day, status="close-confirmed", entry=90.0, stop=80.0,
                target_1to1=120.0, one_r=20.0, rr=3.0, right_high=100.0, pause_type="red_wick")
    _write(tmp_path / "ly", day, [{**base, "stock_code": "1234", "pos52": 0.7, "above_ema21": True},   # 舊紀錄：自己算
                                  {**base, "stock_code": "5678", "pos52": 0.3, "above_ema21": True, "combo_ok": False}])
    rc = load_records(tmp_path / "ly")
    assert dict(zip(rc["code"], rc["combo"])) == {"1234": True, "5678": False}
    pos = track_laoyu(rc, frames_to_panel({"1234.TW": df, "5678.TW": df}))
    out = tmp_path / "out"
    out.mkdir()
    pos.to_csv(out / "laoyu_positions.csv", index=False)
    pos = pd.read_csv(out / "laoyu_positions.csv", dtype={"code": str})          # 走一次 CSV：布林變字串也要認得
    assert [n for v, n, _, _ in variant_stats(pos, "std", combo=True) if v == "ALL1"] == [1]
    assert [n for v, n, _, _ in variant_stats(pos.drop(columns="combo"), "std", combo=True) if v == "ALL1"] == [0]
    txt = "\n".join(weekly_lines(pos, day, day))
    assert "位階≥50%＋收在EMA21上：本週 1｜累計 1" in txt and "符合：一比一全出" in txt and "不符合：一比一全出" in txt
    assert any("符合位階≥50%" in x and "跌破擺動低點" in x for x in summary_lines(pos))
    html = "\n".join(sn._laoyu_html(out))
    assert "組合標記與大盤 B 多空分開統計" in html and "✓" in html


def test_market_b_state_and_split(tmp_path):
    from research_v2.shadow.laoyu_track import market_b, summary_lines
    d = dates(130)
    up = np.r_[np.linspace(100, 130, 100), np.linspace(130, 100, 30)]       # 上漲 100 天後急跌 → 轉空
    tx = pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "close": up})
    m = market_b(tx)
    days = list(tx["date"])
    assert days[30] not in m                              # 前 60 根不給狀態
    assert m[days[99]] is True and m[days[129]] is False
    assert market_b(None) == {}
    closes = np.r_[np.full(10, 90.0), np.linspace(92, 130, 120)]
    df = pd.DataFrame({"Open": closes, "High": closes + 1, "Low": closes - 1, "Close": closes, "Volume": 2e6}, index=d)
    base = dict(pattern="std", stock_name="測試", status="close-confirmed", entry=90.0, stop=80.0, target_1to1=120.0,
                one_r=20.0, rr=3.0, right_high=100.0, pause_type="red_wick", pos52=0.8, above_ema21=True)
    for k, i in (("1111", 99), ("2222", 125), ("3333", 5)):
        _write(tmp_path / "ly", days[i], [{**base, "stock_code": k, "signal_date": days[i], "entry": closes[i],
                                          "stop": closes[i] - 10, "target_1to1": closes[i] + 15}])
    rc = load_records(tmp_path / "ly")
    pos = track_laoyu(rc, frames_to_panel({f"{k}.TW": df for k in ("1111", "2222", "3333")}), tx)
    got = dict(zip(pos.loc[pos["entry_mode"] == "close", "code"], pos.loc[pos["entry_mode"] == "close", "market_b"]))
    assert got["1111"] is True and got["2222"] is False and got["3333"] is None
    closed = pos.assign(st_ALL1="CLOSED", ret_ALL1=1.0)
    n = {mk: [x for v, x, _, _ in variant_stats(closed, "std", market=mk) if v == "ALL1"][0] for mk in (True, False, None)}
    assert n == {True: 1, False: 1, None: 3}              # 沒有大盤資料的那筆多空兩邊都不算
    txt = "\n".join(weekly_lines(pos, days[0], days[-1]))
    assert "大盤B多頭：本週 1｜累計 1" in txt
    assert any("大盤B空頭" in x for x in summary_lines(pos))
