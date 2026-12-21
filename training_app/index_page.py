"""大盤策略頁（價位看板）。設計：docs/superpowers/specs/2026-12-21-index-board-design.md

流程：處理元件送回的動作（每個 seq 只處理一次）→ 加權指數歷史（13:30 後接上證交所當天收盤）
→ index_strategy 重算 → 價位尺資料 → 只算打開的那個面板 → 畫元件。
規則都在 repo 根目錄的 index_strategy／research_index，邏輯在 board/ 套件，這裡只做組裝與快取。
"""
from __future__ import annotations

import os
from datetime import datetime, time
from pathlib import Path

import streamlit as st

from fresh_modules import drop_stale

drop_stale("board", Path(__file__).with_name("board"))   # Streamlit Cloud 更新程式後，記憶體裡的舊模組丟掉重載
drop_stale("sim", Path(__file__).with_name("sim"))

import board  # noqa: E402,F401  （把 repo 根目錄加進 sys.path，index_strategy、research_index 才 import 得到）
from board import backtest, logic  # noqa: E402
from board.data import fetch_index_history, merge_today  # noqa: E402
from board.ui import index_board  # noqa: E402
from sim import prices  # noqa: E402
from sim.gate import FailGate  # noqa: E402
from sim.rules import TPE, is_trading_day  # noqa: E402

import index_strategy as ix  # noqa: E402

AUTO_FROM, AUTO_TO = time(8, 30), time(13, 35)   # 這段時間每 60 秒自動更新（開盤切到盤中、收盤切到當天收盤）


def secret(name, default=""):
    try:
        return st.secrets.get(name, os.environ.get(name, default))
    except (FileNotFoundError, KeyError):
        return os.environ.get(name, default)


# ── 快取的外部資料（抓失敗拋例外，Streamlit 不快取例外）────────────────
@st.cache_resource(show_spinner=False)
def _gate() -> FailGate:
    return FailGate(ttl=300)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _holidays_cached(year: int) -> frozenset:
    got = prices.holiday_table(year)
    if got is None:
        raise LookupError(year)
    return frozenset(got)   # 還沒公布的年份是空集合，也照樣快取


def _holidays(year: int) -> set[str]:
    """今年＋明年休市日；抓不到只跳過週末（5 分鐘內不重抓）。"""
    out: set[str] = set()
    for y in (year, year + 1):
        out |= _gate().call(("holidays", y), lambda y=y: _holidays_cached(y), frozenset())
    return out


@st.cache_data(ttl=600, show_spinner=False)
def _history(end: str):
    return fetch_index_history(end, secret("FINMIND_TOKEN"))


@st.cache_data(ttl=30, show_spinner=False)
def _quote():
    return ix.mis_quote()


@st.cache_data(ttl=3600, show_spinner=False)
def _backtest(end: str) -> dict:
    return backtest.run(backtest.build_series(backtest.fetch_inputs(end, secret("FINMIND_TOKEN"))))


def _auto(now: datetime, holidays: set[str]) -> bool:
    t = now.astimezone(TPE)
    return is_trading_day(t.date().isoformat(), holidays) and AUTO_FROM <= t.time() < AUTO_TO


# ── 元件送回的動作 ─────────────────────────────────────────
def handle_event() -> None:
    ev = st.session_state.get("index_board")
    if not isinstance(ev, dict) or not isinstance(ev.get("seq"), int) or ev["seq"] <= st.session_state.get("board_ack", 0):
        return
    if ev.get("type") == "pane":
        st.session_state["board_pane"] = ev.get("pane") if ev.get("pane") in ("k", "c", "p") else None
    elif ev.get("type") == "refresh":
        _quote.clear()
        _history.clear()
    st.session_state["board_ack"] = ev["seq"]


def pane_data(pane, hist, st_df, asof: str):
    if pane is None:
        return None
    try:
        if pane == "k":
            return backtest.kline_payload(hist, st_df)
        if pane == "c":
            return logic.changes(st_df)
        return _backtest(asof)
    except Exception as e:  # noqa: BLE001  面板失敗只影響那個面板，價位尺照常
        return {"error": str(e) or e.__class__.__name__}


def board_view(auto_at_start: bool) -> None:
    handle_event()
    now = datetime.now(TPE)
    holidays = _holidays(now.year)
    if _auto(now, holidays) != auto_at_start:   # 跨過自動更新時段的邊界：整頁重跑，重新決定要不要每 60 秒更新
        st.rerun(scope="app")
    today = now.date().isoformat()
    live = logic.is_live(now, holidays)
    after_close = is_trading_day(today, holidays) and now.time() >= logic.CLOSE_TIME
    try:
        hist, src = _history(today)
    except Exception as e:  # noqa: BLE001
        st.error(f"加權指數資料取不到：{e}")
        return
    quote = _quote() if (live or after_close) else None
    hist, used = merge_today(hist, quote if after_close else None, now, holidays)
    st_df = ix.compute(hist["date"], hist["close"])
    main = logic.board_args(st_df, quote if live else None, now, holidays, src + ("＋證交所即時行情" if used else ""))
    pane = st.session_state.get("board_pane")
    index_board({"main": main, "pane": pane, "data": pane_data(pane, hist, st_df, main["asof"]),
                 "ack": st.session_state.get("board_ack", 0)})


_now = datetime.now(TPE)
_auto_now = _auto(_now, _holidays(_now.year))
st.fragment(board_view, run_every="60s" if _auto_now else None)(_auto_now)
