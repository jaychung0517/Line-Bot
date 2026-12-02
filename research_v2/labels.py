"""V2 案例標籤：V1.3 結構停損 R0、先達 2R 標籤、E0～E3 × EMA5/EMA10 八模式出場。

結構停損（沿用 research_backtest/v13_year1_dynamic_replay.py 的參數）
  ATR14    ：T 日（含）往前 14 根真實波幅簡單平均
  錨點     ：T−30～T−3 內最近一個「左右各 2 根」確認的 swing low；沒有則用 T−20～T−1 最低價
             （V1.3 的 Spring／FVG／MA10 回測／低檔整理型態錨點需型態旗標，V2 尚未實作；
               V1.3 程式在有 swing low 時一律優先用 swing low，因此只影響找不到 swing low 的少數事件）
  創高替代 ：T 收盤 > 前 20 日最高價，且（進場 − 錨點）> 2.5 ATR → 改用 T 日最低價
  有效範圍 ：0.25 ATR ≤ R0 ≤ 4 ATR，否則不採用
進場（同 V1.3）：T+1 開盤；開盤 > T 收盤 ×1.01 視為不成交（>3% 跳空亦同）
2R 標籤：T+1～T+40 先達 進場 + 2R、且之前未觸停損（開盤跳空先判斷；同日兩者皆觸及視為先停損）
八模式：直接呼叫 research_backtest.v13_wave_target_then_ema.simulate（比例成本、第 3 日進展檢查）
價格：以進場日為基準，用官方除權息／減資係數把前後價格換成同一口徑（研究規格 V1.2 §18）
"""
import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from research_backtest.v13_structural_dynamic_r_engine import Entry
from research_backtest.v13_wave_target_then_ema import Bar, ExitHypothesis, simulate

POST = 40
FAR_ATR, MIN_ATR, MAX_ATR = 2.5, 0.25, 4.0
MODES = [f"{e}_EMA{n}" for e in ("E0", "E1", "E2", "E3") for n in (5, 10)]
ACT = {"E0": "immediate", "E1": "first", "E2": "second", "E3": "second"}


def tick_of(p):
    return 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1.0 if p < 1000 else 5.0


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def swing_low(L, i, back=30):
    for j in range(i - 3, max(2, i - back) - 1, -1):
        lo = L[j]
        if lo < min(L[j - 2], L[j - 1], L[j + 1], L[j + 2]):
            return lo
    return None


def label_event(O, H, L, C, i, ref_close):
    """回傳 (status, dict)；價格陣列已調整為進場日口徑。"""
    entry = O[i + 1]
    if entry > ref_close * 1.03:
        return "NO_ENTRY_GAP_GT_3PCT", None
    if entry > ref_close * 1.01:
        return "NO_ENTRY_ABOVE_LIMIT", None
    tr = [max(H[j] - L[j], abs(H[j] - C[j - 1]), abs(L[j] - C[j - 1])) for j in range(i - 13, i + 1)]
    A = sum(tr) / 14
    if not A > 0:
        return "INVALID_ATR", None
    sw = swing_low(L, i)
    anchor, typ = (sw, "CONFIRMED_SWING_LOW") if sw is not None else (L[i - 20:i].min(), "PRIOR20_LOW")
    if not 0 < anchor < entry:
        return "INVALID_ANCHOR", None
    if C[i] > H[i - 20:i].max() and (entry - anchor) / A > FAR_ATR:
        if not 0 < L[i] < entry:
            return "INVALID_FAR_NO_TLOW", None
        anchor, typ = L[i], "BREAKOUT_T_LOW_FAR_ANCHOR"
    r = entry - anchor
    if r < MIN_ATR * A or r > MAX_ATR * A:
        return "INVALID_R0_ATR_RANGE", None
    hit_day = stop_day = None
    for k in range(1, POST + 1):
        j = i + k
        if O[j] <= anchor:
            stop_day = k
            break
        if O[j] >= entry + 2 * r:
            hit_day = k
            break
        if L[j] <= anchor:
            stop_day = k
            break
        if H[j] >= entry + 2 * r:
            hit_day = k
            break
    seg_h, seg_l = H[i + 1:i + POST + 1], L[i + 1:i + POST + 1]
    stop_any = np.flatnonzero(seg_l <= anchor)
    upto = (stop_any[0] + 1) if len(stop_any) else POST
    return "OK", dict(entry=float(entry), initial_stop=float(anchor), anchor_type=typ, atr14=float(A),
                      R0=float(r), R0_pct=float(r / entry * 100), R0_atr=float(r / A),
                      success_2R=hit_day is not None, days_to_2R=hit_day, stop_day=stop_day,
                      reachable_max_R=float((seg_h[:upto].max() - entry) / r),
                      raw_max_R40=float((seg_h.max() - entry) / r),
                      raw_min_R40=float((seg_l.min() - entry) / r),
                      ret_T5=float((C[i + 5] / entry - 1) * 100), ret_T10=float((C[i + 10] / entry - 1) * 100),
                      ret_T20=float((C[i + 20] / entry - 1) * 100), ret_T40=float((C[i + 40] / entry - 1) * 100))


def eight_modes(dates, O, H, L, C, i, d):
    e5, e10 = ema(C, 5), ema(C, 10)
    # 只用 V2 驗收保證乾淨的 T−80～T（更早的列可能有旗標資料）
    asof = [Bar(dates[k], O[k], H[k], L[k], C[k]) for k in range(max(0, i - 80), i + 1)]
    nxt = [Bar(dates[k], O[k], H[k], L[k], C[k], e5[k], e10[k]) for k in range(i + 1, i + POST + 1)]
    spec = Entry(signal_close=C[i], signal_high=H[i], prior_completed_k_low=L[i],
                 pattern_structural_stop=d["initial_stop"], atr14_prior=d["atr14"])
    out = {}
    for m in MODES:
        e = m.split("_")[0]
        e3 = e == "E3"
        p = ExitHypothesis(trail_after=ACT[e], trail_ema=5 if m.endswith("EMA5") else 10,
                           sell_first=.25 if e3 else 0.0, sell_second=.25 if e3 else 0.0,
                           breakeven_after_first_partial=e3, tick_size=tick_of(d["entry"]) if e3 else None)
        try:
            res = simulate(spec, asof, nxt, p)
        except ValueError as exc:
            out[m] = ("ERROR", None, None, str(exc)[:60])
            continue
        r = res["net_R"] if res["status"] == "SIMULATED_EXIT" else None
        out[m] = (res["status"], r, res.get("exit_date"), res.get("reason"))
    return out


def build(px: pd.DataFrame, events: pd.DataFrame, modes_for="success") -> pd.DataFrame:
    """px：普通股日 K（含 factor），events：要標籤的 (code, date, ratio)。"""
    px = px.sort_values(["code", "date"]).reset_index(drop=True)
    idx = {k: i for i, k in enumerate(zip(px["code"], px["date"]))}
    codes = px["code"].to_numpy()
    dates = px["date"].to_numpy()
    raw = {k: px[k].to_numpy(float) for k in ("open", "high", "low", "close")}
    # 每股累積係數（log 累加），價格換算到任意基準日 e：p[k] * C[e] / C[k]
    logf = np.log(px["factor"].to_numpy(float))
    cum = pd.Series(logf).groupby(px["code"].to_numpy()).cumsum().to_numpy()
    rows = []
    for code, t, ratio in zip(events["code"], events["date"], events["ratio"]):
        i = idx.get((code, t))
        if i is None or i < 130 or i + POST >= len(px) or codes[i + POST] != code or codes[i - 130] != code:
            continue
        s, e_ = i - 130, i + POST + 1
        scale = np.exp(cum[i + 1] - cum[s:e_])
        O, H, L, C = (raw[k][s:e_] * scale for k in ("open", "high", "low", "close"))
        j = i - s
        status, d = label_event(O, H, L, C, j, C[j])
        row = {"code": code, "T": t, "ratio": float(ratio), "status": status}
        if d:
            row.update(d)
            if modes_for == "all" or (modes_for == "success" and d["success_2R"]):
                m = eight_modes(dates[s:e_], O, H, L, C, j, d)
                for name, (st, r, xd, why) in m.items():
                    row[f"{name}_status"], row[f"{name}_R"], row[f"{name}_exit"] = st, r, xd
                done = [v[1] for v in m.values() if v[1] is not None]
                row["modes_completed"] = len(done)
                row["median_net_R_8mode"] = float(np.median(done)) if done else None
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from research_v2.gallery import load_prices
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    px = load_prices(Path(a.data), Path(a.factors))
    ev = pd.read_parquet(a.events)
    ev = ev[ev["liquid"] & ev["clean"]]
    if a.limit:
        ev = ev.sample(a.limit, random_state=1)
    df = build(px, ev)
    df.to_parquet(a.out, index=False)
    ok = df[df["status"] == "OK"]
    print(df["status"].value_counts().to_string())
    print(f"有效 R0 {len(ok):,}；先達 2R {int(ok['success_2R'].sum()):,}（{100 * ok['success_2R'].mean():.1f}%）；"
          f"R0 中位數 {ok['R0_pct'].median():.2f}%／{ok['R0_atr'].median():.2f} ATR")
    print(ok["anchor_type"].value_counts().to_string())


if __name__ == "__main__":
    main()
