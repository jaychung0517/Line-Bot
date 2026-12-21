"""大盤策略頁：價位尺、距離、盤中狀態與調整紀錄（純函式，不連網）。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

import index_strategy as ix
from sim.rules import TPE, is_trading_day, next_trading_day

NEAR_PCT = 2.0      # |距收盤 %| ≤ 2：明天很可能碰到
FAR_PCT = 10.0      # |距收盤 %| > 10：明天漲停跌停也到不了
CLOSE_TIME = time(13, 30)
OPEN_TIME = time(9, 0)
SINCE = "2016-01-01"
WEEK = "一二三四五六日"


def tier(pct: float) -> str:
    a = abs(pct)
    if a <= NEAR_PCT + 1e-9:
        return "near"
    if a > FAR_PCT + 1e-9:
        return "far"
    return "mid"


def _tpe(now: datetime) -> datetime:
    return now.astimezone(TPE)


def is_live(now: datetime, holidays: set[str]) -> bool:
    """交易日 09:00 ≤ 台灣時間 < 13:30。"""
    t = _tpe(now)
    return is_trading_day(t.date().isoformat(), holidays) and OPEN_TIME <= t.time() < CLOSE_TIME


def expected_close_day(now: datetime, holidays: set[str]) -> str:
    """現在應該已經有的最新收盤日：交易日 13:30 以後是今天，否則往前最近一個交易日。"""
    t = _tpe(now)
    d = t.date()
    if is_trading_day(d.isoformat(), holidays) and t.time() >= CLOSE_TIME:
        return d.isoformat()
    d -= timedelta(days=1)
    while not is_trading_day(d.isoformat(), holidays):
        d -= timedelta(days=1)
    return d.isoformat()


def target_day(last_close: str, holidays: set[str]) -> str:
    """觸發價適用的收盤日：最新收盤日的下一個交易日。"""
    return next_trading_day(last_close, holidays)


def day_label(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}/{d.day}（{WEEK[d.weekday()]}）"


def alloc_short(x: float) -> str:
    """曝險倍數 → 短配置：0＝現金、1＝0050 100%、1～2＝0050＋正2。"""
    x = float(x)
    if x <= 1e-9:
        return "現金"
    if x < 1 - 1e-9:
        return f"0050 {x * 100:.0f}%＋現金 {(1 - x) * 100:.0f}%"
    if x <= 1 + 1e-9:
        return "0050 100%"
    return f"0050 {(2 - x) * 100:.0f}%＋正2 {(x - 1) * 100:.0f}%"


def levels(trig: list[dict], close: float, live: float | None) -> list[dict]:
    """每個觸發價加上距收盤的點數、%（以及距盤中 %）與遠近分級；順序照 trig。"""
    out = []
    for t in trig:
        p = float(t["price"])
        pct = (p / close - 1) * 100
        out.append({"price": p, "dir": t["dir"], "text": t["text"], "tag": t["tag"], "dyn": bool(t["dyn"]),
                    "pts": p - close, "pct": pct,
                    "live_pct": None if live is None else (p / live - 1) * 100, "tier": tier(pct)})
    return out


def _sgn_pct(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.1f}%"


def _n(v: float) -> str:
    return f"{v:,.0f}"


def state_line(st: pd.DataFrame) -> str:
    r = st.iloc[-1]
    b = f"B {'持有中' if r['b'] else '出場中'}（{ix._label(ix._since(st, 'b'))} 起）"
    bottom = "加碼期間" if r["on"] else "等待確認" if r["armed"] else "未成立"
    tail = "（B 買回時直接 100% 正2）" if r["on"] and not r["b"] else ""
    return f"{b}・底部{bottom}{tail}"


def details(st: pd.DataFrame) -> list[list[str]]:
    """「策略狀態明細」三列：底部、波動、均線。"""
    r = st.iloc[-1]
    if r["on"]:
        bottom = f"前高 {_n(r['peak'])}、這段低點 {_n(r['low'])}"
    elif r["armed"]:
        bottom = f"已跌滿 25%，這段低點 {_n(r['low'])}"
    else:
        bottom = f"距一年高點 {_sgn_pct((r['close'] / r['hi252'] - 1) * 100)}"
    vol = f"{r['vol20']:.1f}%" + ("（偏高，I 不加碼）" if r["want"] <= 1 + 1e-9 else f"（I 目標 {r['want']:.2f} 倍）")
    ema = (f"EMA20 {_n(r['ema20'])}｜EMA60 {_n(r['ema60'])}｜EMA200 {_n(r['ema200'])}，"
           f"指數{'站上' if r['bull'] else '低於'} EMA200")
    return [["底部", bottom], ["波動", vol], ["均線", ema]]


def changes(st: pd.DataFrame, since: str = SINCE) -> list[dict]:
    """曝險有變的判斷日（新的在前）：{d, frm, to, close, why}。"""
    ex = st["expo"].to_numpy(dtype=float)
    dates = st["date"].to_numpy()
    out = []
    for i in np.flatnonzero(np.abs(np.diff(ex)) > 1e-9) + 1:
        if dates[i] < since:
            continue
        out.append({"d": str(dates[i]), "frm": round(float(ex[i - 1]), 2), "to": round(float(ex[i]), 2),
                    "close": round(float(st["close"].iloc[i]), 2), "why": ix.reason_text(st.iloc[: i + 1])})
    return out[::-1]


def board_args(st: pd.DataFrame, quote: dict | None, now: datetime, holidays: set[str], src: str) -> dict:
    """預設畫面（價位尺）要的全部資料，可直接 JSON。st 最後一列＝最新收盤。"""
    r = st.iloc[-1]
    asof = str(r["date"])
    close = float(r["close"])
    today = _tpe(now).date().isoformat()
    if not is_live(now, holidays):
        live_state = "off"
    elif not quote or quote.get("date") != today or quote.get("close") is None:
        live_state = "fail"
    else:
        live_state = "on"
    live = None
    if live_state == "on":
        v = float(quote["close"])
        live = {"time": str(quote.get("time") or "")[:5], "value": v, "pts": v - close, "pct": (v / close - 1) * 100}
    expected = expected_close_day(now, holidays)
    return {
        "asof": asof,
        "prev": float(st["close"].iloc[-2]) if len(st) > 1 else None,
        "close": close,
        "alloc": ix.alloc_text(r),
        "state": state_line(st),
        "details": details(st),
        "title": f"{day_label(target_day(asof, holidays))} 收盤的觸發價",
        "levels": levels(ix.triggers(st), close, live["value"] if live else None),
        "live": live,
        "live_state": live_state,
        "stale": asof < expected,
        "expected": expected,
        "src": src,
    }
