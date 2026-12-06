# -*- coding: utf-8 -*-
"""老余破底翻：標準破底翻／ICT破底翻／互換（日K、無未來函數）。規格 docs/superpowers/specs/2026-12-06-laoyu-breakdown-design.md

獨立模組，由主程式呼叫（同 index_strategy.py 的做法）；任何錯誤都吞掉，不影響原本選股。
  標準破底翻 laoyu_std：兩點一線支撐區 → 破底（下紅圈）→ 收回 → 右紅圈 → 回測支撐區（黃圈）出現停頓K。
  ICT破底翻  laoyu_ict：下紅圈為近 40 根新低 → 收盤站上藍圈（結構轉換）→ 回到 50% 以下（折價區）出現停頓K；
                        最低價跌破下紅圈就作廢。
  互換       laoyu_swap：下紅圈為近 40 根新低（同 ICT）→ 右紅圈高於藍圈（至少 1 ATR）→ 回測藍圈
                        （藍圈與黃圈「兩點一線」：最低價回到藍圈＋0.5 ATR 以內、收盤不跌破藍圈−容忍）出現停頓K。
                        壓力變支撐。藍圈＝下紅圈前最近的擺動高點（同 ICT 的藍圈）。
  三者都不要求爆量（只記錄）。
出場（使用者定義）：1R＝右紅圈高點−下紅圈低點；一比一目標＝右紅圈高點＋1R；停損＝下紅圈低點。
  例：高 100、低 80、進場 90 → 目標 120、風險 10、報酬 30 → 1:3。

主程式用法：reset() → 每檔 scan() → 報告最後附加 report_block() → 盤後 save_records() 成功才發 detail_message()。
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

MODULE_VERSION = "laoyu v1.3 (2026-12-06)"   # v1.1：同一結構只發一次；v1.2：加 combo_ok 標記；v1.3：加互換
LABEL = {"std": "標準破底翻", "ict": "ICT破底翻", "swap": "互換"}
STRATEGY = {"std": "laoyu_std", "ict": "laoyu_ict", "swap": "laoyu_swap"}
PAUSE_TXT = {"black_wick": "長下影黑K", "red_wick": "有下影紅K", "big_red": "大紅K", "doji_wick": "長下影十字線",
             "inside": "內包K", "engulf": "紅K吞噬"}


@dataclass
class LaoyuParams:
    piv_l: int = 3                 # 擺動點：左 3 根、右 2 根確認（右側就是確認延遲）
    piv_r: int = 2
    atr_n: int = 14
    min_bars: int = 130

    max_b_age: int = 40            # 下紅圈最多是幾根K以前
    max_rally_bars: int = 25       # 下紅圈到右紅圈最多幾根
    max_pullback_bars: int = 15    # 右紅圈到今天最多幾根
    min_pullback_bars: int = 1
    min_rally_atr: float = 1.5     # 右紅圈−下紅圈 至少幾倍 ATR

    # 標準破底翻（兩點一線）
    line_lookback: int = 120
    gap_min: int = 8
    gap_max: int = 80
    tol_atr: float = 0.5           # 兩點價差容忍（ATR 與 % 取大）
    tol_pct: float = 0.03
    bounce_atr: float = 1.0        # 兩點之間的反彈（藍圈）
    break_min_atr: float = 0.1
    break_max_atr: float = 2.5     # 超過＝真崩跌
    break_max_pct: float = 0.08
    max_bars_below: int = 7
    touch_atr: float = 0.5         # 黃圈：最低價回到「支撐區上緣＋0.5 ATR」以內
    a_rally_min_atr: float = 1.0   # 右紅圈至少高出支撐區上緣幾倍 ATR

    # ICT破底翻
    b_new_low_lookback: int = 40
    mss_by: str = "close"          # 收盤站上藍圈才算結構轉換
    zone_level: float = 0.50       # 回到 50%（等價位）以下才算進入黃圈

    # 互換（藍圈壓力變支撐；容忍沿用兩點一線的 tol_atr／tol_pct，進區沿用 touch_atr，右紅圈高出沿用 a_rally_min_atr）

    # 停頓K
    max_zone_wait: int = 5         # 進入黃圈後最多等幾根
    doji_body: float = 0.10        # 十字線：實體 ≤ 高低差 10%
    doji_wick: float = 0.50        # 　　　　下影 ≥ 高低差 50%
    red_wick: float = 0.15         # 有下影紅K：下影 ≥ 高低差 15%
    big_red_atr: float = 0.8       # 大紅K：實體 ≥ 0.8 ATR
    big_red_close: float = 0.70    # 　　　收盤位於當日區間上 30%

    min_rr: float = 1.0
    fierce_bar_atr: float = 1.8    # 只記錄：破底前是否很兇
    fierce_5d_pct: float = 0.12
    ema_n: int = 21
    surge_ratio: float = 2.0       # 只記錄：爆量


PARAMS = LaoyuParams()


# ------------------------------------------------------------------ 基礎工具
def _atr(h, l, c, n):
    prev = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev), np.abs(l - prev)]), axis=0)
    return pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def _pivot_lows(low, L, R, t, start=0):
    """到第 t 根為止已確認的擺動低點（i + R <= t），不偷看未來。"""
    return [i for i in range(max(L, start), t - R + 1)
            if low[i] <= low[i - L:i + R + 1].min() and low[i] < low[i - L:i].min()]


def _pivot_highs(high, L, R, t, start=0):
    return [i for i in range(max(L, start), t - R + 1)
            if high[i] >= high[i - L:i + R + 1].max() and high[i] > high[i - L:i].max()]


def _date(idx, k):
    if k is None:
        return None
    x = idx[k]
    return str(x.date()) if hasattr(x, "date") else str(x)


def pause_type(o, h, l, c, k, atr_k, p: LaoyuParams = PARAMS):
    """停頓K類型（見規格 §2）；實體黑K、沒有下影的十字線、其他 → None。"""
    rng = h[k] - l[k]
    if not rng > 0:
        return None
    body = abs(c[k] - o[k])
    lw = min(o[k], c[k]) - l[k]
    if body <= p.doji_body * rng:
        return "doji_wick" if lw >= p.doji_wick * rng else None
    if c[k] < o[k]:
        return "black_wick" if lw > body else None          # 下影 ≤ 實體＝實體黑K，不吃
    if body >= p.big_red_atr * atr_k and (c[k] - l[k]) / rng >= p.big_red_close:
        return "big_red"
    if k > 0 and c[k - 1] < o[k - 1] and o[k] <= c[k - 1] and c[k] >= o[k - 1]:
        return "engulf"
    if lw >= p.red_wick * rng:
        return "red_wick"
    if k > 0 and h[k] <= h[k - 1] and l[k] >= l[k - 1]:
        return "inside"
    return None


def retrace_band(x):
    if x is None or not np.isfinite(x):
        return None
    if x < 0.5:
        return "未達50%"
    if x < 0.618:
        return "50–62%"
    if x < 0.79:
        return "OTE 62–79%"
    return "79–100%"


def _quality(o, h, l, c, v, t, p, est_volume):
    rng = h[t] - l[t]
    vt = est_volume if est_volume else v[t]
    prev, v5, v60 = v[t - 1], v[t - 5:t].mean(), v[t - 60:t].mean()
    surge = max(vt / prev if prev else 0.0, vt / v5 if v5 else 0.0, vt / v60 if v60 else 0.0)
    yr = slice(max(0, t - 251), t + 1)
    hi, lo = h[yr].max(), l[yr].min()
    ema = pd.Series(c[:t + 1]).ewm(span=p.ema_n, adjust=False).mean().to_numpy()
    return dict(close_pos=round(float((c[t] - l[t]) / rng if rng > 0 else 0.5), 3),
                is_red=bool(c[t] > o[t] and c[t] > c[t - 1]),
                surge=round(float(surge), 2), has_surge=bool(surge >= p.surge_ratio),
                pos52=round(float((c[t] - lo) / (hi - lo) if hi > lo else 0.5), 3),
                above_ema21=bool(c[t] > ema[t]),
                ema21_slope10=round(float(ema[t] / ema[t - 10] - 1), 4))


COMBO_POS52 = 0.5
COMBO_TXT = "位階≥50%＋收在EMA21上"


def combo_ok(r: dict) -> bool | None:
    """組合標記（十年回測建議）：52 週位階 ≥ 50% 且收盤在 EMA21 之上。只記錄不擋；欄位缺漏回傳 None。"""
    pos, above = r.get("pos52"), r.get("above_ema21")
    if pos is None or above is None:
        return None
    return bool(float(pos) >= COMBO_POS52 and bool(above))


def _fierce(o, c, a, b, p):
    w0 = max(b - 5, 0)
    long_black = bool(((o[w0:b + 1] - c[w0:b + 1]) >= p.fierce_bar_atr * a[b]).any())
    return bool(long_black or (c[w0] > 0 and 1 - c[b] / c[w0] >= p.fierce_5d_pct))


def _exit_plan(entry, b_low, h_high):
    one_r = h_high - b_low
    target = h_high + one_r
    risk = entry - b_low
    rr = (target - entry) / risk if risk > 0 else 0.0
    return dict(one_r=round(float(one_r), 4), target_1to1=round(float(target), 4), stop=round(float(b_low), 4),
                risk=round(float(risk), 4), rr=round(float(rr), 2))


# ------------------------------------------------------------------ 偵測
def _yellow(o, h, l, c, a, t, p, h_idx, touch_level, close_floor):
    """右紅圈後第一次進入黃圈；收盤不破 close_floor；今天是進區後第一根停頓K。回傳 (進區索引, 停頓K類型) 或 None。"""
    enter = next((k for k in range(h_idx + 1, t + 1) if l[k] <= touch_level), None)
    if enter is None or t - enter > p.max_zone_wait:
        return None
    if close_floor is not None and c[enter:t + 1].min() < close_floor:
        return None
    pt = pause_type(o, h, l, c, t, a[t], p)
    if pt is None or any(pause_type(o, h, l, c, k, a[k], p) for k in range(enter, t)):
        return None                                  # 之前已有停頓K → 那天已發過訊號
    return enter, pt


SETTLED = "settled"   # 結構成立但今天不發（已發過／還沒到黃圈）：不再找別組配對或更早的結構，避免同一結構重複發


def _structures(h, l, t, p):
    """候選 (下紅圈 b, 右紅圈 h_idx)，由近到遠。"""
    out = []
    for b in reversed(_pivot_lows(l, p.piv_l, p.piv_r, t, start=t - p.max_b_age)):
        if l[b + 1:t + 1].min() <= l[b]:            # 之後（含今天）不可再破下紅圈
            continue
        seg = h[b + 1:t]
        if not len(seg):
            continue
        h_idx = b + 1 + int(np.argmax(seg))
        if h_idx - b > p.max_rally_bars or not (p.min_pullback_bars <= t - h_idx <= p.max_pullback_bars):
            continue
        if h[t] >= h[h_idx]:
            continue
        out.append((b, h_idx))
    return out


def _detect_std(o, h, l, c, a, t, p, b, h_idx):
    A = a[b]
    piv = [i for i in _pivot_lows(l, p.piv_l, p.piv_r, b - 1, start=b - p.line_lookback) if i < b]
    for j2 in range(len(piv) - 1, 0, -1):
        for j1 in range(j2 - 1, -1, -1):
            i1, i2 = piv[j1], piv[j2]
            gap = i2 - i1
            if gap < p.gap_min:
                continue
            if gap > p.gap_max:
                break
            L1, L2 = l[i1], l[i2]
            if abs(L1 - L2) > max(p.tol_atr * A, p.tol_pct * min(L1, L2)):
                continue
            zb, zt = min(L1, L2), max(L1, L2)
            if l[i1:i2 + 1].min() < zb - 1e-9:
                continue
            brk = [k for k in range(i2 + 1, b + 1) if l[k] < zb - p.break_min_atr * A]
            if not brk:
                continue
            first_break = brk[0]
            if any(c[k] > zt for k in range(first_break, b)):
                continue                             # 破底後收回又再破 → 不是同一段
            if h[i1:i2].max() - zt < p.bounce_atr * A:
                continue
            depth = zb - l[b]
            if depth < p.break_min_atr * A or depth > p.break_max_atr * A or depth > p.break_max_pct * zb:
                continue
            reclaim = [k for k in range(b, h_idx + 1) if c[k] > zt]
            if not reclaim or sum(c[k] < zb for k in range(first_break, reclaim[0])) > p.max_bars_below:
                continue
            if h[h_idx] - zt < p.a_rally_min_atr * A:
                continue
            y = _yellow(o, h, l, c, a, t, p, h_idx, zt + p.touch_atr * a[h_idx], zb)
            if y is None:
                return SETTLED                       # 第一組成立的兩點一線就是這個結構的支撐區
            return dict(zone_enter=y[0], pause_type=y[1], p1=i1, p2=i2, zone_bottom=round(float(zb), 4),
                        zone_top=round(float(zt), 4), blue_high=round(float(h[i1:i2].max()), 4),
                        break_depth_atr=round(float(depth / A), 3))
    return None


def _blue(h, l, t, p, b):
    """下紅圈須為近 N 根新低；藍圈＝下紅圈前最近一個已確認的擺動高點。不成立回傳 None。"""
    if l[b] > l[max(0, b - p.b_new_low_lookback):b + 1].min():
        return None
    piv_hi = [j for j in _pivot_highs(h, p.piv_l, p.piv_r, t, start=b - p.b_new_low_lookback) if j < b]
    return piv_hi[-1] if piv_hi else None


def _detect_ict(o, h, l, c, a, t, p, b, h_idx):
    blue = _blue(h, l, t, p, b)
    if blue is None:
        return None
    rally = c[b + 1:h_idx + 1] if p.mss_by == "close" else h[b + 1:h_idx + 1]
    if rally.max() <= h[blue]:
        return None                                  # 沒有結構轉換
    lvl = h[h_idx] - p.zone_level * (h[h_idx] - l[b])
    y = _yellow(o, h, l, c, a, t, p, h_idx, lvl, None)   # 下紅圈失效已由 _structures 檢查
    if y is None:
        return SETTLED
    return dict(zone_enter=y[0], pause_type=y[1], blue_idx=blue, blue_high=round(float(h[blue]), 4),
                zone_50=round(float(lvl), 4), mss_by=p.mss_by)


def _detect_swap(o, h, l, c, a, t, p, b, h_idx):
    """互換：右紅圈高於藍圈，回檔到藍圈附近（與藍圈兩點一線，不必同價）出現停頓K。"""
    blue = _blue(h, l, t, p, b)
    if blue is None:
        return None
    bh, A = h[blue], a[h_idx]
    if h[h_idx] - bh < p.a_rally_min_atr * A:
        return None                                  # 右紅圈要明顯高於藍圈，回檔才有「回測」
    tol = max(p.tol_atr * A, p.tol_pct * bh)
    floor = bh - tol
    y = _yellow(o, h, l, c, a, t, p, h_idx, bh + p.touch_atr * A, floor)
    if y is None:
        return SETTLED
    rally = c[b + 1:h_idx + 1]
    return dict(zone_enter=y[0], pause_type=y[1], blue_idx=blue, blue_high=round(float(bh), 4),
                zone_bottom=round(float(floor), 4), zone_top=round(float(bh + p.touch_atr * A), 4),
                blue_close_break=bool(rally.max() > bh),
                yellow_vs_blue=round(float((l[y[0]:t + 1].min() - bh) / A), 3))


def detect_laoyu(df: pd.DataFrame, p: LaoyuParams | None = None, mode: str = "close",
                 est_volume: float | None = None) -> list:
    """df：日K（Open/High/Low/Close/Volume），最後一根是今天。回傳 0～3 筆（標準、ICT、互換各最多一筆）。
    回測時對 df.iloc[:t+1] 逐日呼叫即可，不會偷看未來。"""
    p = p or PARAMS
    if df is None:
        return []
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["Open", "High", "Low", "Close", "Volume"])
    if len(df) < p.min_bars:
        return []
    o, h, l, c, v = (df[k].to_numpy(float) for k in ["Open", "High", "Low", "Close", "Volume"])
    a = _atr(h, l, c, p.atr_n)
    t = len(df) - 1
    if not np.isfinite(a[t]) or a[t] <= 0:
        return []
    found, idx = {}, df.index
    for b, h_idx in _structures(h, l, t, p):
        if h[h_idx] - l[b] < p.min_rally_atr * a[b]:
            continue
        for kind, fn in (("std", _detect_std), ("ict", _detect_ict), ("swap", _detect_swap)):
            if kind in found:
                continue
            geo = fn(o, h, l, c, a, t, p, b, h_idx)
            if geo is None:
                continue
            plan = _exit_plan(c[t], l[b], h[h_idx])
            if geo is SETTLED or plan["rr"] < p.min_rr:
                found[kind] = None                   # 最近的成立結構今天不發 → 這個型態今天就不發
                continue
            leg = h[h_idx] - l[b]
            deep = float((h[h_idx] - l[h_idx + 1:t + 1].min()) / leg)
            rec = dict(strategy=STRATEGY[kind], pattern=kind, label=LABEL[kind],
                       status="intraday-provisional" if mode == "intraday" else "close-confirmed",
                       signal_date=_date(idx, t), break_low_date=_date(idx, b), break_low=float(l[b]),
                       right_high_date=_date(idx, h_idx), right_high=float(h[h_idx]), entry=float(c[t]), **plan,
                       retrace=round(deep, 3), retrace_band=retrace_band(deep),
                       retrace_close=round(float((h[h_idx] - c[t]) / leg), 3), fierce_break=_fierce(o, c, a, b, p),
                       atr=round(float(a[t]), 4),
                       **_quality(o, h, l, c, v, t, p, est_volume if mode == "intraday" else None))
            for k2, v2 in geo.items():
                rec[k2 + "_date" if k2 in ("p1", "p2", "blue_idx", "zone_enter") else k2] = (
                    _date(idx, v2) if k2 in ("p1", "p2", "blue_idx", "zone_enter") else v2)
            rec["combo_ok"] = combo_ok(rec)
            rec["signal_id"] = f"{rec['strategy']}:{rec['signal_date']}"
            found[kind] = rec
        if len(found) == len(LABEL):
            break
    return [found[k] for k in LABEL if found.get(k)]


# ------------------------------------------------------------------ 主程式介面
BUFFER: list = []


def enabled() -> bool:
    return os.getenv("LAOYU_SHADOW", "1") == "1"


def reset():
    BUFFER.clear()


def scan(code: str, name: str, df: pd.DataFrame, mode: str = "close", est_volume: float | None = None,
         extra: dict | None = None) -> list:
    """主程式每檔呼叫一次；錯誤吞掉回傳 []。"""
    try:
        recs = detect_laoyu(df, mode=mode, est_volume=est_volume)
        for r in recs:
            r.update(stock_code=str(code), stock_name=name, signal_id=f"{code}:{r['signal_id']}",
                     module_version=MODULE_VERSION, **(extra or {}))
            BUFFER.append(r)
        return recs
    except Exception as e:  # noqa: BLE001
        print(f"[laoyu] {code} 略過：{e}")
        return []


def _pos_text(r):
    x = r.get("pos52")
    return f"{x * 100:.0f}%" if x is not None else "資料不足"


def report_block(max_per_section: int = 10, records: list | None = None) -> str:
    """附加在主程式報告最後的區塊（每個型態一塊；格式同主程式：• 代碼 名稱   [位階 / 1:RR]）。"""
    recs = BUFFER if records is None else records
    lines = []
    for kind in LABEL:
        items = sorted((r for r in recs if r["pattern"] == kind), key=lambda r: -r["rr"])
        n = len(items)
        title = f"🔍 {LABEL[kind]}"
        lines.append(f"{title} ({n})" if n <= max_per_section else f"{title} (共{n}檔，列前{max_per_section})")
        lines += [f"• {r['stock_code']} {r['stock_name']}   [{_pos_text(r)} / 1:{r['rr']:.1f}]"
                  for r in items[:max_per_section]] or ["無符合標的"]
        lines.append("")
    return "\n".join(lines).rstrip()


def _px(x):
    return f"{x:,.2f}"


def detail_message(trade_date: str, records: list | None = None, max_per_section: int = 15,
                   title_note: str = "") -> str | None:
    """盤後詳細訊息；沒有訊號回傳 None。"""
    recs = BUFFER if records is None else records
    if not recs:
        return None
    L = [f"🔍 {int(trade_date[5:7])}/{int(trade_date[8:10])}{title_note}"]
    for kind in LABEL:
        items = sorted((r for r in recs if r["pattern"] == kind), key=lambda r: -r["rr"])
        if not items:
            continue
        L += ["", f"【{LABEL[kind]}】"]
        for r in items[:max_per_section]:
            k = PAUSE_TXT.get(r.get("pause_type"), r.get("pause_type") or "")
            if kind == "ict" and r.get("retrace") is not None:
                k += f"｜回檔 {r['retrace'] * 100:.0f}%" + ("（OTE）" if str(r.get("retrace_band")).startswith("OTE") else "")
            if kind == "swap" and r.get("blue_high") is not None:
                k += f"｜回測藍圈 {_px(r['blue_high'])}"
            L += [f"{r['stock_code']} {r['stock_name']} 收 {_px(r['entry'])}",
                  f"停損 {_px(r['stop'])}｜目標 {_px(r['target_1to1'])}｜1:{r['rr']:.1f}", k, ""]
        if len(items) > max_per_section:
            L.append(f"…另 {len(items) - max_per_section} 檔")
        if L[-1] == "":
            L.pop()
    L += ["", "目標＝一比一（右紅圈＋1R）", "到目標先賣一半，停損移到成本", "影子追蹤中"]
    return "\n".join(L)


def save_records(folder: str, trade_date: str, run_at: str, records: list | None = None) -> str | None:
    """盤後寫 laoyu_日期.jsonl。當天檔案已存在（已發過）回傳 None，不覆蓋。"""
    recs = BUFFER if records is None else records
    path = Path(folder) / f"laoyu_{trade_date}.jsonl"
    if path.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    header = dict(_type="run", trade_date=trade_date, run_at=run_at, module_version=MODULE_VERSION,
                  n=len(recs), params=asdict(PARAMS))
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(header, ensure_ascii=False) + "\n")
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False, default=float) + "\n")
    return str(path)


def run_close(trade_date: str, run_at: str, send, folder: str | None = None) -> str:
    """主程式盤後呼叫：存檔成功（當天第一次）才發詳細訊息。回傳說明文字。"""
    try:
        path = save_records(folder or os.getenv("LAOYU_DIR", "laoyu_signals"), trade_date, run_at)
        if path is None:
            return "今天已記錄過，略過"
        msg = detail_message(trade_date)
        if msg:
            send(msg)
        return f"{len(BUFFER)} 筆 → {path}"
    except Exception as e:  # noqa: BLE001
        return f"失敗（不影響選股）：{e}"


# ------------------------------------------------------------------ 格式預覽
def preview_messages() -> list:
    """範例資料（非真實訊號），讓使用者確認 LINE 版面。"""
    ex = [dict(pattern="std", stock_code="0001", stock_name="範例一", pos52=0.35, rr=3.0, entry=90.0, stop=80.0,
               target_1to1=120.0, pause_type="black_wick", retrace=0.55, retrace_band="50–62%"),
          dict(pattern="std", stock_code="0002", stock_name="範例二", pos52=0.22, rr=2.4, entry=45.3, stop=42.1,
               target_1to1=53.0, pause_type="doji_wick", retrace=0.6, retrace_band="50–62%"),
          dict(pattern="ict", stock_code="0003", stock_name="範例三", pos52=0.41, rr=3.6, entry=152.5, stop=144.0,
               target_1to1=183.0, pause_type="engulf", retrace=0.70, retrace_band="OTE 62–79%"),
          dict(pattern="swap", stock_code="0004", stock_name="範例四", pos52=0.66, rr=1.8, entry=58.2, stop=52.0,
               target_1to1=69.4, pause_type="red_wick", blue_high=57.5)]
    head = "【格式預覽｜範例資料，不是今天的訊號】\n\n"
    main = (head + "📊【盤後收盤】(主程式原本內容不變，以下區塊附加在最後)\n…\n\n" + report_block(records=ex))
    return [main, head + detail_message("2026-12-08", records=ex)]
