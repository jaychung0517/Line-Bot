import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import laoyu_shadow as ly  # noqa: E402
from laoyu_shadow import _exit_plan, detect_laoyu, pause_type  # noqa: E402

# 書籤形狀：下跌→P1→藍圈→P2→反彈→破底(下紅圈)→右紅圈→黃圈→上漲
BOOKMARK = [(0, 140), (120, 138), (160, 100), (172, 110), (185, 100.5), (192, 107), (200, 96.5), (210, 112),
            (216, 100.9), (240, 125)]
ICT_ONLY = [(0, 140), (120, 138), (170, 112), (178, 118), (190, 100), (200, 121), (206, 109), (230, 130)]
NO_MSS = [(0, 140), (120, 138), (170, 112), (178, 120), (190, 100), (200, 117), (206, 108), (230, 130)]
SWAP = [(0, 140), (120, 138), (160, 106), (170, 115), (185, 100), (200, 128), (208, 115.3), (230, 135)]
SWAP_LOST = [(0, 140), (120, 138), (160, 106), (170, 115), (185, 100), (200, 128), (208, 109), (230, 135)]
DEEP = [(0, 140), (120, 138), (160, 100), (172, 110), (185, 100.5), (192, 107), (200, 85), (210, 108),
        (216, 101.5), (240, 125)]


def build(keys, seed=1, noise=0.25):
    rng = np.random.default_rng(seed)
    xs, ys = zip(*keys)
    n = xs[-1] + 1
    mid = np.interp(np.arange(n), xs, ys) + rng.normal(0, noise, n)
    o, c = np.r_[mid[0], mid[:-1]], mid
    h = np.maximum(o, c) + np.abs(rng.normal(0, 0.4, n))
    lo = np.minimum(o, c) - np.abs(rng.normal(0, 0.4, n))
    v = rng.integers(800, 1500, n).astype(float) * 1000
    return pd.DataFrame(dict(Open=o, High=h, Low=lo, Close=c, Volume=v), index=pd.bdate_range("2025-01-01", periods=n))


def hits(df, start=140):
    return [(t, r) for t in range(start, len(df)) for r in detect_laoyu(df.iloc[:t + 1])]


def test_bookmark_fires_once_at_first_pause_bar():
    hs = hits(build(BOOKMARK))
    assert [(t, r["pattern"]) for t, r in hs] == [(217, "std"), (217, "ict")]
    r = hs[0][1]
    assert r["label"] == "標準破底翻" and r["pause_type"] == "red_wick"
    assert abs(r["stop"] - r["break_low"]) < 1e-3 and abs(r["target_1to1"] - (2 * r["right_high"] - r["break_low"])) < 1e-3


def test_solid_black_in_zone_waits_for_pause():
    df = build(BOOKMARK)
    k = 217                                          # 改成實體黑K → 不吃；下一根改成長下影十字線
    df.iloc[k, :4] = [102.4, 102.5, 101.0, 101.1]
    df.iloc[k + 1, :4] = [101.3, 101.6, 100.7, 101.3]
    assert pause_type(*(df[c].to_numpy() for c in ["Open", "High", "Low", "Close"]), k, 1.0) is None
    hs = hits(df)
    assert {t for t, _ in hs} == {k + 1}
    assert all(r["pause_type"] == "doji_wick" for _, r in hs)


def test_ict_only_and_negative_shapes():
    hs = hits(build(ICT_ONLY, seed=3))
    assert hs and all(r["pattern"] == "ict" for _, r in hs)
    assert hs[0][1]["retrace"] >= 0.5 and hs[0][1]["retrace_band"] in ("50–62%", "OTE 62–79%", "79–100%")
    assert not any(r["pattern"] == "ict" for _, r in hits(build(NO_MSS, seed=3)))
    assert not any(r["pattern"] == "std" for _, r in hits(build(DEEP)))


def test_no_lookahead_and_unsorted_duplicates():
    df = build(BOOKMARK)
    t = 217
    assert detect_laoyu(df.iloc[:t + 1]) == detect_laoyu(pd.concat([df.iloc[:t + 1], df.iloc[[5]]]).iloc[::-1])


def test_pause_types():
    def pt(bars, atr=1.0):
        o, h, lo, c = (np.array(x, float) for x in zip(*bars))
        return pause_type(o, h, lo, c, len(bars) - 1, atr)
    prev = (10.5, 10.6, 9.8, 10.0)                   # 前一根黑K
    assert pt([prev, (10.0, 10.1, 9.0, 9.7)]) == "black_wick"     # 收黑、下影 0.7 > 實體 0.3
    assert pt([prev, (10.0, 10.1, 9.6, 9.65)]) is None            # 實體黑K
    assert pt([prev, (10.0, 10.05, 9.2, 10.0)]) == "doji_wick"
    assert pt([prev, (10.0, 10.5, 9.95, 10.01)]) is None          # 沒有下影的十字線
    assert pt([prev, (9.9, 11.0, 9.85, 10.95)]) == "big_red"
    assert pt([prev, (9.95, 10.7, 9.9, 10.6)], atr=5) == "engulf"
    assert pt([(10.0, 10.8, 9.0, 10.4), (9.8, 10.3, 9.6, 10.1)], atr=5) == "red_wick"
    assert pt([(10.0, 10.8, 9.0, 10.4), (9.95, 10.3, 9.94, 10.2)], atr=5) == "inside"


def test_user_example_one_to_three():
    p = _exit_plan(90, 80, 100)
    assert p["target_1to1"] == 120 and p["stop"] == 80 and p["rr"] == 3.0


def test_interface_report_detail_and_save(tmp_path):
    ly.reset()
    df = build(BOOKMARK).iloc[:218]
    assert ly.scan("9999", "壞資料", pd.DataFrame({"x": [1]})) == []
    assert len(ly.scan("1234", "測試", df, extra={"quote_source": "MIS"})) == 2
    block = ly.report_block()
    assert block.splitlines()[0] == "🔍 標準破底翻 (1)"
    assert "• 1234 測試   [" in block and "/ 1:4.8]" in block and "🔍 ICT破底翻 (1)" in block
    assert ly.report_block(records=[]).splitlines() == ["🔍 標準破底翻 (0)", "無符合標的", "", "🔍 ICT破底翻 (0)", "無符合標的",
                                                       "", "🔍 互換 (0)", "無符合標的"]
    msg = ly.detail_message("2025-10-31")
    assert msg.splitlines()[0] == "🔍 10/31" and "【標準破底翻】" in msg and "停損" in msg
    assert ly.detail_message("2025-10-31", records=[]) is None
    sent = []
    assert "筆" in ly.run_close("2025-10-31", "2025-10-31T13:35:00+08:00", sent.append, folder=str(tmp_path))
    assert ly.run_close("2025-10-31", "2025-10-31T14:35:00+08:00", sent.append, folder=str(tmp_path)) == "今天已記錄過，略過"
    assert len(sent) == 1
    lines = (tmp_path / "laoyu_2025-10-31.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["_type"] == "run" and len(lines) == 3
    assert json.loads(lines[1])["signal_id"] == "1234:laoyu_std:2025-10-31"


def test_preview_messages():
    m = ly.preview_messages()
    assert len(m) == 2 and "範例" in m[0] and "🔍 標準破底翻 (2)" in m[0] and "【ICT破底翻】" in m[1]
    assert "🔍 互換 (1)" in m[0] and "【互換】" in m[1] and "回測藍圈 57.50" in m[1]


def _walk(seed, n=400):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 0.004, n))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.008, n)))
    lo = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.008, n)))
    return pd.DataFrame(dict(Open=o, High=h, Low=lo, Close=c, Volume=1e6), index=pd.bdate_range("2020-01-01", periods=n))


def test_same_structure_signals_only_once():
    """同一個下紅圈＋右紅圈只能發一次（回測發現：兩點一線有多組配對時會換一組再發）。"""
    for seed in (12, 19, 22, 32, 35, 36, 38):
        seen = set()
        for t, r in hits(_walk(seed), start=130):
            k = (r["pattern"], r["break_low_date"], r["right_high_date"])
            assert k not in seen, (seed, k, r["signal_date"])
            seen.add(k)


def test_combo_flag_recorded_not_filtering():
    assert ly.combo_ok({"pos52": 0.5, "above_ema21": True}) is True
    assert ly.combo_ok({"pos52": 0.49, "above_ema21": True}) is False
    assert ly.combo_ok({"pos52": 0.9, "above_ema21": False}) is False
    assert ly.combo_ok({"pos52": 0.9}) is None
    rs = detect_laoyu(build(BOOKMARK).iloc[:218])
    assert len(rs) == 2 and all(r["combo_ok"] == ly.combo_ok(r) for r in rs)


def test_swap_retest_of_blue():
    """互換：右紅圈高於藍圈，回到藍圈附近停頓才發；回檔太深（收盤跌破藍圈−容忍）不發。書籤形狀回到舊支撐，不是互換。"""
    for seed in (1, 2, 3):
        hs = hits(build(SWAP, seed=seed))
        assert [r["pattern"] for _, r in hs] == ["swap"], seed       # 回檔 45% 沒到 50%：不是 ICT
        r = hs[0][1]
        assert r["label"] == "互換" and r["strategy"] == "laoyu_swap" and r["right_high"] - r["blue_high"] > r["atr"]
        assert r["zone_bottom"] < r["blue_high"] < r["zone_top"] and abs(r["stop"] - r["break_low"]) < 1e-3
        assert r["blue_close_break"] is True and r["signal_id"].startswith("laoyu_swap:")
    assert not any(r["pattern"] == "swap" for _, r in hits(build(SWAP_LOST)))
    assert not any(r["pattern"] == "swap" for _, r in hits(build(BOOKMARK)))
