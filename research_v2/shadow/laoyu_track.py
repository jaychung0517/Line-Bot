"""老余破底翻（標準／ICT／互換）的影子追蹤（規格 docs/superpowers/specs/2026-12-06-laoyu-breakdown-design.md §6）。

資料：主程式盤後寫的 laoyu_signals/laoyu_YYYY-MM-DD.jsonl（只收 close-confirmed）。
追蹤：
  1. laoyu_ext_signals()：併入既有外部追蹤（隔天開盤、5/10/20 日、−10%／+20%／40 日），和「主程式｜彈簧」比。
  2. track_laoyu()：結構出場。進場兩種：close＝訊號日收盤（主要）、open＝隔天開盤（對照）。
     達一比一前：最低價碰停損 → 停損（開盤已低於停損用開盤價）；同日碰停損與目標算停損；最長 40 個交易日。
     達一比一：賣一半，隔天起停損移到「進場價＋來回成本」；剩下一半同時模擬 VARIANTS，最長再 60 個交易日。
價格用影子掃描的還原價；停損／目標依訊號日還原比例換算。報酬一律保守成本（全額手續費＋證交稅＋一檔滑價）。
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import COMBO_TXT, LABEL, PAUSE_TXT, _atr, _pivot_lows, combo_ok
from research_v2.mainline.exits import COST_CONS, net_pct
from research_v2.mainline.features import pit_adjusted
from research_v2.qa_rules import tick_of

SRC = {k: f"主程式｜{v}" for k, v in LABEL.items()}
VARIANTS = ("ALL1", "T2R", "EMA5", "EMA10", "EMA20", "LOW3", "ATR", "SWING")
VARIANT_TXT = {"ALL1": "一比一全出", "T2R": "第二目標2R", "EMA5": "跌破EMA5", "EMA10": "跌破EMA10", "EMA20": "跌破EMA20",
               "LOW3": "跌破3日低", "ATR": "高點回落2.5ATR", "SWING": "跌破擺動低點"}
PHASE_TXT = {"PENDING": "等待進場", "NO_ENTRY": "未進場", "NO_DATA": "無資料", "OPEN": "持有中", "STOP": "停損",
             "TARGET": "達一比一", "MAX_HOLD": "滿40日"}
REC_COLS = ["pattern", "code", "date", "name", "entry", "stop", "target", "one_r", "rr", "right_high", "pause_type",
            "retrace", "retrace_band", "combo"]
MAX_FIRST, MAX_REST, ATR_MULT = 40, 60, 2.5
ROUND_TRIP = 2 * COST_CONS.fee + COST_CONS.tax          # 保本停損＝進場價×(1＋來回成本)


def load_records(folder) -> pd.DataFrame:
    rows = []
    for p in sorted(Path(folder).glob("laoyu_????-??-??.jsonl")) if folder and Path(folder).exists() else []:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("_type") == "run" or r.get("status") != "close-confirmed":
                continue
            rows.append({"pattern": r["pattern"], "code": str(r["stock_code"]), "date": r["signal_date"],
                         "name": r.get("stock_name", ""), "entry": r["entry"], "stop": r["stop"],
                         "target": r["target_1to1"], "one_r": r["one_r"], "rr": r["rr"], "right_high": r["right_high"],
                         "pause_type": r.get("pause_type"), "retrace": r.get("retrace"),
                         "retrace_band": r.get("retrace_band"),
                         "combo": r["combo_ok"] if r.get("combo_ok") is not None else combo_ok(r)})
    df = pd.DataFrame(rows, columns=REC_COLS)
    return df.drop_duplicates(["pattern", "code", "date"]).sort_values(["date", "pattern", "code"]).reset_index(drop=True)


def laoyu_ext_signals(rec: pd.DataFrame) -> pd.DataFrame:
    from research_v2.shadow.external import EXT_COLS
    if not len(rec):
        return pd.DataFrame(columns=EXT_COLS)
    return pd.DataFrame({"source": rec["pattern"].map(SRC), "code": rec["code"], "date": rec["date"], "name": rec["name"],
                         "note": rec["pause_type"].map(lambda x: PAUSE_TXT.get(x, ""))})[EXT_COLS]


# ---------------------------------------------------------------- 單筆模擬
def simulate(O, H, L, C, A, ema: dict, i: int, entry: float, stop: float, target: float, one_r: float,
             entry_mode: str = "close") -> dict:
    """回傳 {"phase": 狀態, "target_j": 達標索引或 None, "variants": {代號: (status, sells, j_exit, reason)}}。
    sells＝[(比例, 價格)]；status 為 OPEN 時最後一筆是最新收盤的市值。"""
    s, last = i + 1, len(O) - 1
    if s > last:
        return {"phase": "PENDING", "target_j": None, "variants": {}}
    if entry_mode == "open" and not (np.isfinite(O[s]) and stop < O[s] < target):
        return {"phase": "NO_ENTRY", "target_j": None, "variants": {}}

    def all_v(status, sells, j, why):
        return {v: (status, list(sells), j, why) for v in VARIANTS}

    jt, first = None, None
    for j in range(s, min(last, i + MAX_FIRST) + 1):
        if not np.isfinite(O[j]):
            continue
        gap_ok = not (entry_mode == "open" and j == s)
        if gap_ok and O[j] <= stop:
            first = ("STOP", O[j], j); break
        if L[j] <= stop:
            first = ("STOP", stop, j); break
        if H[j] >= target:
            jt = j; break
        if j == i + MAX_FIRST:
            first = ("MAX_HOLD", C[j], j); break
    if first:
        return {"phase": first[0], "target_j": None, "variants": all_v("CLOSED", [(1.0, first[1])], first[2], first[0])}
    if jt is None:
        jl = _last_valid(C, s, last)
        return {"phase": "OPEN", "target_j": None, "variants": all_v("OPEN", [(1.0, C[jl])], jl, "OPEN")}

    half_px = max(target, O[jt]) if (entry_mode != "open" or jt != s) else target
    be, t2 = entry * (1 + ROUND_TRIP), target + one_r
    swing = _pivot_lows(L, 3, 2, last, start=max(3, i - 10))
    out = {"ALL1": ("CLOSED", [(1.0, half_px)], jt, "TARGET")}
    for v in VARIANTS[1:]:
        out[v] = _rest(v, O, H, L, C, A, ema, jt, last, half_px, be, t2, s, swing)
    return {"phase": "TARGET", "target_j": jt, "variants": out}


def _last_valid(C, s, last):
    v = [j for j in range(s, last + 1) if np.isfinite(C[j])]
    return v[-1] if v else s


def _rest(v, O, H, L, C, A, ema, jt, last, half_px, be, t2, s, swing):
    sells, pending, hc = [(0.5, half_px)], None, np.nanmax(C[s:jt + 1])
    for j in range(jt, min(last, jt + MAX_REST) + 1):
        if not np.isfinite(O[j]):
            continue
        if j > jt:
            if pending:
                return "CLOSED", sells + [(0.5, O[j])], j, pending
            if O[j] <= be:
                return "CLOSED", sells + [(0.5, O[j])], j, "BREAKEVEN"
            if L[j] <= be:
                return "CLOSED", sells + [(0.5, be)], j, "BREAKEVEN"
        if v == "T2R" and H[j] >= t2:
            return "CLOSED", sells + [(0.5, max(t2, O[j]) if j > jt else t2)], j, "T2R"
        hc = max(hc, C[j])
        if v.startswith("EMA") and C[j] < ema[int(v[3:])][j]:
            pending = v
        elif v == "LOW3" and j >= 3 and C[j] < np.nanmin(L[j - 3:j]):
            pending = v
        elif v == "ATR" and C[j] < hc - ATR_MULT * A[j]:
            pending = v
        elif v == "SWING":
            done = [k for k in swing if k + 2 <= j]
            if done and C[j] < L[done[-1]]:
                pending = v
        if j == jt + MAX_REST:
            return "CLOSED", sells + [(0.5, C[j])], j, "MAX_HOLD"
    jl = _last_valid(C, jt, last)
    return "OPEN", sells + [(0.5, C[jl])], jl, "OPEN"


# ---------------------------------------------------------------- 全部追蹤
MARKET_TXT = "大盤B多頭"


def above_state(c: np.ndarray, e: np.ndarray, band: float) -> np.ndarray:
    """站上／跌破均線的狀態（同大盤研究 research_index.strategies._above_state）：
    跌破 EMA×(1−band) 才轉弱，站回 EMA×(1+band) 才轉強。"""
    st = np.empty(len(c), bool)
    cur = bool(c[0] > e[0]) if len(c) else False
    for i in range(len(c)):
        if cur and c[i] < e[i] * (1 - band):
            cur = False
        elif not cur and c[i] > e[i] * (1 + band):
            cur = True
        st[i] = cur
    return st


def market_b(taiex: pd.DataFrame | None) -> dict:
    """{日期: 大盤 B 多頭與否}：加權指數跌破 EMA60 超過 2% 轉空、站回 EMA60 以上 2% 轉多（大盤策略的核心濾網）。
    當天收盤判斷。資料前 60 根均線還不穩，不給狀態。"""
    if taiex is None or not len(taiex):
        return {}
    t = taiex[["date", "close"]].dropna().drop_duplicates("date").sort_values("date")
    c = t["close"].astype(float).to_numpy()
    st = above_state(c, pd.Series(c).ewm(span=60, adjust=False).mean().to_numpy(), 0.02)
    return dict(zip(t["date"].astype(str).to_numpy()[60:], (bool(x) for x in st[60:])))


POS_COLS = (REC_COLS + ["market_b", "entry_mode", "phase", "entry_price", "target_date", "phase_end_date"]
            + [f"{p}_{v}" for v in VARIANTS for p in ("st", "ret", "days", "why")])


def track_laoyu(rec: pd.DataFrame, panel: pd.DataFrame, taiex: pd.DataFrame | None = None) -> pd.DataFrame:
    if not len(rec):
        return pd.DataFrame(columns=POS_COLS)
    out, cache, mkt = [], {}, market_b(taiex)
    for _, r in rec.iterrows():
        code = str(r["code"])
        if code not in cache:
            sub = panel[panel["code"].astype(str) == code].reset_index(drop=True) if len(panel) else pd.DataFrame()
            cache[code] = pit_adjusted(sub.assign(**{k: False for k in ("F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC",
                                                                         "F_OFF_TICK", "F_EMERGING", "F_LIMIT")})) if len(sub) else sub
        a = cache[code]
        for mode in ("close", "open"):
            row = {k: r[k] for k in REC_COLS}
            row.update({k: None for k in POS_COLS if k not in row}, entry_mode=mode, market_b=mkt.get(str(r["date"])))
            dates = a["date"].to_numpy() if len(a) else np.array([])
            if not len(a) or r["date"] not in set(dates):
                row["phase"] = "PENDING" if not len(a) or r["date"] > dates[-1] else "NO_DATA"
                out.append(row); continue
            i = int(np.where(dates == r["date"])[0][0])
            O, H, L, C = (a["a_" + k].to_numpy(float) for k in ("open", "high", "low", "close"))
            scale = C[i] / a.at[i, "close"] if a.at[i, "close"] else 1.0
            A = _atr(H, L, C, 14)
            ema = {n: a[f"ema{n}"].to_numpy(float) for n in (5, 10, 20)}
            entry = r["entry"] * scale if mode == "close" else (O[i + 1] if i + 1 < len(O) else np.nan)
            res = simulate(O, H, L, C, A, ema, i, entry, r["stop"] * scale, r["target"] * scale, r["one_r"] * scale, mode)
            row["phase"] = res["phase"]
            if res["target_j"] is not None:
                row["target_date"] = dates[res["target_j"]]
            if res["variants"]:
                row["entry_price"] = round(float(entry / scale), 2)
                tick = float(tick_of(np.array([entry / scale]))[0]) * scale
                for v, (st, sells, j, why) in res["variants"].items():
                    row.update({f"st_{v}": st, f"ret_{v}": round(net_pct(entry, sells, COST_CONS, tick), 3),
                                f"days_{v}": int(j - i), f"why_{v}": why})
                if res["phase"] in ("STOP", "MAX_HOLD"):
                    row["phase_end_date"] = dates[res["variants"]["ALL1"][2]]
            out.append(row)
    return pd.DataFrame(out, columns=POS_COLS)


# ---------------------------------------------------------------- 報表文字
def _pct(x):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.1f}%"


def _flag(p: pd.DataFrame, col: str, want: bool = True) -> pd.Series:
    """布林欄位（舊 CSV 沒有、或沒有資料 → 兩邊都不算）；CSV 讀回來可能是字串。"""
    if col not in p:
        return pd.Series(False, index=p.index)
    s = p[col].map(lambda x: str(x).strip().lower())
    return s.isin(("true", "1", "1.0")) if want else s.isin(("false", "0", "0.0"))


def _combo_mask(p: pd.DataFrame) -> pd.Series:
    return _flag(p, "combo")


def variant_stats(pos: pd.DataFrame, pattern: str, mode: str = "close", combo: bool | None = None,
                  market: bool | None = None) -> list[tuple]:
    """[(代號, 已結束筆數, 平均報酬, 勝率)]；停損的單每種出場都算同一個結果。
    combo＝True/False 只算符合／不符合組合標記的；market＝True/False 只算訊號日大盤 B 多頭／空頭的（沒有大盤資料的不算）。"""
    if not len(pos):
        return [(v, 0, None, None) for v in VARIANTS]
    p = pos[(pos["pattern"] == pattern) & (pos["entry_mode"] == mode)]
    if combo is not None:
        p = p[_flag(p, "combo", combo)]
    if market is not None:
        p = p[_flag(p, "market_b", market)]
    res = []
    for v in VARIANTS:
        c = pd.to_numeric(p.loc[p[f"st_{v}"] == "CLOSED", f"ret_{v}"], errors="coerce").dropna()
        res.append((v, len(c), float(c.mean()) if len(c) else None, float((c > 0).mean()) if len(c) else None))
    return res


def weekly_lines(pos: pd.DataFrame, start: str, end: str) -> list[str]:
    L = []
    for kind, label in LABEL.items():
        p = pos[(pos["pattern"] == kind) & (pos["entry_mode"] == "close")] if len(pos) else pd.DataFrame(columns=POS_COLS)
        new = int(p["date"].between(start, end).sum())
        ph = p["phase"].value_counts()
        L += [f"・{label}", f"　本週新增 {new}｜累計 {len(p)}",
              f"　停損 {ph.get('STOP', 0)}｜達一比一 {ph.get('TARGET', 0)}｜持有中 {ph.get('OPEN', 0)}"]
        st = {v: (n, m) for v, n, m, _ in variant_stats(pos, kind)}
        n1, m1 = st["ALL1"]
        if n1:
            L.append(f"　一比一全出 {_pct(m1)}（{n1} 筆）")
            rest = [(m, v, n) for v, (n, m) in st.items() if v != "ALL1" and n and m is not None]
            if rest:
                m, v, n = max(rest)
                L.append(f"　留一半最佳 {VARIANT_TXT[v]} {_pct(m)}（{n} 筆）")
        L += _combo_lines(p, kind, start, end)
        L.append("")
    return L[:-1]


def _combo_lines(p: pd.DataFrame, kind: str, start: str, end: str) -> list[str]:
    """組合標記（位階≥50%＋EMA21上）分開統計：符合的看一比一全出與留一半擺動低點，不符合的看一比一全出。"""
    if not len(p):
        return []
    m = _combo_mask(p)
    yes = {v: (n, x) for v, n, x, _ in variant_stats(p, kind, combo=True)}
    no = {v: (n, x) for v, n, x, _ in variant_stats(p, kind, combo=False)}
    L = [f"　{COMBO_TXT}：本週 {int((m & p['date'].between(start, end)).sum())}｜累計 {int(m.sum())}"]
    if yes["ALL1"][0]:
        L.append(f"　　符合：一比一全出 {_pct(yes['ALL1'][1])}｜留一半擺動低點 {_pct(yes['SWING'][1])}"
                 f"（{yes['ALL1'][0]}／{yes['SWING'][0]} 筆）")
    if no["ALL1"][0]:
        L.append(f"　　不符合：一比一全出 {_pct(no['ALL1'][1])}（{no['ALL1'][0]} 筆）")
    up = {v: (n, x) for v, n, x, _ in variant_stats(p, kind, market=True)}
    dn = {v: (n, x) for v, n, x, _ in variant_stats(p, kind, market=False)}
    L.append(f"　{MARKET_TXT}：本週 {int((_flag(p, 'market_b') & p['date'].between(start, end)).sum())}"
             f"｜累計 {int(_flag(p, 'market_b').sum())}")
    if up["ALL1"][0] or dn["ALL1"][0]:
        L.append(f"　　一比一全出：多頭 {_pct(up['ALL1'][1])}（{up['ALL1'][0]}）｜空頭 {_pct(dn['ALL1'][1])}（{dn['ALL1'][0]}）")
    both = {v: (n, x) for v, n, x, _ in variant_stats(p, kind, combo=True, market=True)}
    if both["SWING"][0]:
        L.append(f"　　組合＋多頭：留一半擺動低點 {_pct(both['SWING'][1])}（{both['SWING'][0]} 筆）")
    return L


def summary_lines(pos: pd.DataFrame) -> list[str]:
    L = ["| 型態 | 範圍 | 出場方式 | 已結束 | 平均（保守） | 勝率 |", "|---|---|---|---:|---:|---:|"]
    for kind, label in LABEL.items():
        for scope, cb, mk in (("全部", None, None), (f"符合{COMBO_TXT}", True, None), ("不符合", False, None),
                              (f"{MARKET_TXT}", None, True), ("大盤B空頭", None, False),
                              (f"符合組合＋{MARKET_TXT}", True, True)):
            for v, n, m, w in variant_stats(pos, kind, combo=cb, market=mk):
                if (cb is not None or mk is not None) and v not in ("ALL1", "SWING"):
                    continue
                L.append(f"| {label} | {scope} | {VARIANT_TXT[v]} | {n} | {_pct(m)} | {'—' if w is None else f'{w:.0%}'} |")
    return L
