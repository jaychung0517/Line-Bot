"""大盤策略頁：加權指數歷史（含開高低）與收盤後接上當天收盤。

網路只在 fetch_index_history（與 index_strategy.mis_quote）裡；merge_today 是純函式。"""
from __future__ import annotations

from datetime import datetime
import json
import urllib.request

import pandas as pd

import index_strategy as ix
from sim.rules import TPE, is_trading_day

from .logic import CLOSE_TIME

COLS = ["date", "open", "high", "low", "close"]


def _get(url: str, headers: dict) -> dict:
    req = urllib.request.Request(url, headers={**ix.UA, **headers})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())


def _clean(df: pd.DataFrame, end: str) -> pd.DataFrame:
    df = df[COLS].copy()
    df["date"] = df["date"].astype(str).str[:10]
    for c in COLS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["close"] > 0) & (df["date"] <= end)]
    return df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)


def _finmind(end: str, token: str, getter) -> pd.DataFrame | None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    rows = (getter or _get)(ix.FINMIND.format(end=end), headers).get("data") or []
    if not rows:
        return None
    t = pd.DataFrame(rows).rename(columns={"max": "high", "min": "low"})
    return t if set(COLS) <= set(t.columns) else None


def _yahoo() -> pd.DataFrame | None:
    import yfinance as yf
    y = yf.download("^TWII", start="1999-01-01", progress=False, auto_adjust=False)
    if y is None or not len(y):
        return None
    col = lambda k: y[k].squeeze().to_numpy()  # noqa: E731
    return pd.DataFrame({"date": pd.DatetimeIndex(y.index).strftime("%Y-%m-%d"), "open": col("Open"),
                         "high": col("High"), "low": col("Low"), "close": col("Close")})


def fetch_index_history(end: str, token: str = "", getter=None) -> tuple[pd.DataFrame, str]:
    """1999 年以來加權指數日 K（date, open, high, low, close）與來源：FinMind，失敗或空改 Yahoo ^TWII。"""
    try:
        t = _finmind(end, token, getter)
        if t is not None:
            df = _clean(t, end)
            if len(df):
                return df, "FinMind"
    except Exception as e:  # noqa: BLE001
        print(f"FinMind TAIEX 失敗：{e}")
    try:
        y = _yahoo()
        if y is not None:
            df = _clean(y, end)
            if len(df):
                return df, "Yahoo"
    except Exception as e:  # noqa: BLE001
        print(f"Yahoo ^TWII 失敗：{e}")
    raise RuntimeError("加權指數歷史資料取得失敗（FinMind、Yahoo 都失敗）")


def merge_today(hist: pd.DataFrame, quote: dict | None, now: datetime,
                holidays: set[str]) -> tuple[pd.DataFrame, bool]:
    """今天的收盤只在「交易日、13:30 以後、即時行情日期＝今天且報價時間 ≥ 13:30」才接上（取代 FinMind 的今天那列）。

    今天還沒收盤（或今天不是交易日）時，表裡今天以後的列一律丟掉，不能拿盤中數字當收盤。"""
    t = now.astimezone(TPE)
    today = t.date().isoformat()
    closed = is_trading_day(today, holidays) and t.time() >= CLOSE_TIME
    df = hist[hist["date"] <= today] if closed else hist[hist["date"] < today]
    final = bool(quote) and str(quote.get("time") or "") >= CLOSE_TIME.strftime("%H:%M:%S")   # 報價時間 13:30 以後才是收盤值
    if not (closed and final and quote.get("date") == today and quote.get("close") is not None):
        return df.reset_index(drop=True), False
    c = float(quote["close"])
    row = {"date": today, "close": c, **{k: float(quote[k]) if quote.get(k) is not None else c
                                         for k in ("open", "high", "low")}}
    df = pd.concat([df[df["date"] < today], pd.DataFrame([row])[COLS]], ignore_index=True)
    return df, True
