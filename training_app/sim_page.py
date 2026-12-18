"""模擬下單頁（影子模式手動買賣）。設計：docs/superpowers/specs/2026-12-12-sim-trading-design.md

流程：讀密鑰開試算表（沒設定就是示範模式）→ 處理元件送回的動作（每個 seq 只處理一次）
→ 補待成交的價格 → 組資料畫元件。邏輯都在 sim/ 套件，這裡只做組裝與快取。
"""
from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from fresh_modules import drop_stale

drop_stale("sim", Path(__file__).with_name("sim"))   # Streamlit Cloud 更新程式後，記憶體裡的舊 sim 模組丟掉重載

from sim import chains, ledger, prices, signals  # noqa: E402
from sim.gate import FailGate, Memo
from sim.rules import TPE, next_trading_day, sell_target_date, stop_exit, stop_hit
from sim.sheet import HEADER, GoogleSheetStore, MemoryStore, drive_and_sheets, ensure_header, open_store, session_store
from sim.ui import sim_desk

REPO = Path(__file__).resolve().parents[1]
GOOGLE_KEYS = ("TW_VOLUME_GDRIVE_CLIENT_ID", "TW_VOLUME_GDRIVE_CLIENT_SECRET", "TW_VOLUME_GDRIVE_REFRESH_TOKEN")
FOLDER_KEY = "TW_VOLUME_GDRIVE_FOLDER_ID"
WK = "一二三四五六日"


def secret(name, default=""):
    try:
        return st.secrets.get(name, os.environ.get(name, default))
    except (FileNotFoundError, KeyError):
        return os.environ.get(name, default)


def _md(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}/{d.day}（{WK[d.weekday()]}）"


# ── 快取的外部資料 ─────────────────────────────────────────
# 成功的結果用 st.cache_data 快取；抓失敗拋 LookupError（Streamlit 不快取例外），
# 再由 FailGate 在 5 分鐘內不重抓，來源掛掉時頁面不會每點一下就等一次逾時。

EMPTY_BARS = {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []}


@st.cache_resource(show_spinner=False)
def _gate() -> FailGate:
    return FailGate(ttl=300)


@st.cache_data(ttl=3600, show_spinner=False)
def _bars_cached(code: str, day: str) -> dict:
    bars = prices.fetch_bars(code, day, token=secret("FINMIND_TOKEN"))
    if not bars["d"]:
        raise LookupError(code)
    return bars


def get_bars(code: str, day: str) -> dict:
    return _gate().call(("bars", code, day), lambda: _bars_cached(code, day), EMPTY_BARS)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _info_cached() -> tuple[dict, dict]:
    names, industries = prices.fetch_stock_info(secret("FINMIND_TOKEN"))
    if not names:
        raise LookupError("names")
    return names, industries


def get_names() -> dict:
    return _gate().call("names", _info_cached, ({}, {}))[0]


def get_industries() -> dict:
    return _gate().call("names", _info_cached, ({}, {}))[1]


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def get_chains() -> dict:
    return chains.load_chains()   # repo 裡的櫃買產業鏈對照表（每週由 GitHub Actions 更新）


def industry_of(code: str) -> tuple[str, str]:
    return get_industries().get(code, ""), get_chains().get(code, "")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _holidays_cached(year: int) -> frozenset:
    got = prices.holiday_table(year)
    if got is None:
        raise LookupError(year)
    return frozenset(got)   # 還沒公布的年份是空集合，也照樣快取


def get_holidays(year: int) -> set:
    return set(_gate().call(("holidays", year), lambda: _holidays_cached(year), frozenset()))


# 側邊欄漲跌幅：上市、上櫃分開快取。以前合在一起，櫃買網站逾時時只抓到上市，這份不完整的結果被快取 1 小時，
# 上櫃股整小時都是「—」；現在上櫃自己失敗、15 分鐘後自己再試（每次最多等 2 × 10 秒，不要每 5 分鐘卡一次頁面）。
@st.cache_resource(show_spinner=False)
def _tpex_gate() -> FailGate:
    return FailGate(ttl=900)


@st.cache_data(ttl=3600, show_spinner=False)
def _twse_changes_cached() -> tuple:
    day, got = prices.twse_changes()
    if not got:
        raise LookupError("twse changes")
    return day, got


@st.cache_data(ttl=3600, show_spinner=False)
def _tpex_changes_cached(day: str | None) -> dict:
    got = prices.tpex_changes(day)
    if not got:
        raise LookupError("tpex changes")
    return got


def get_changes() -> dict:
    day, twse = _gate().call("changes", _twse_changes_cached, (None, {}))
    return {**twse, **_tpex_gate().call(("changes", day), lambda: _tpex_changes_cached(day), {})}


# ── 試算表 ──────────────────────────────────────────────

def _google_creds() -> tuple[str, str, str]:
    return tuple(str(secret(k)) for k in GOOGLE_KEYS)


@st.cache_resource(show_spinner=False)
def _sheet_target(folder_id: str, mode: str) -> tuple[str, str]:
    """找（或建立）試算表，回傳 (spreadsheet_id, 網址)。只在第一次或重新部署時連 Drive。"""
    drive, sheets = drive_and_sheets(*_google_creds())
    store, link = open_store(drive, sheets, folder_id, mode)
    return store.id, link


def friendly(e: Exception) -> str:
    status = getattr(getattr(e, "resp", None), "status", None)
    if type(e).__name__ == "RefreshError":
        return "Google 授權已失效，請重新產生 refresh token 並更新 Streamlit 密鑰"
    if status in (401, 403):
        return "Google 試算表沒有權限（請確認 Sheets API 已啟用、密鑰是同一個 OAuth 用戶端）"
    if status == 429:
        return "Google 試算表請求太頻繁，請稍後再試"
    first = (str(e).splitlines() or [""])[0][:160]
    return f"讀寫失敗：{type(e).__name__} {first}".strip()


def open_sheet() -> tuple[object, str, str, str | None]:
    """回傳 (store, 試算表網址, mode, 錯誤訊息)。缺密鑰或開不起來 → 示範模式（記憶體，不寫入）。"""
    demo = st.session_state.setdefault("sim_demo_store", MemoryStore([HEADER]))
    ensure_header(demo)   # 部署前開著的分頁：示範表頭跟著延伸
    folder, creds = str(secret(FOLDER_KEY)), _google_creds()
    if not folder or not all(creds):
        return demo, "", "demo", None
    mode = str(secret("SIM_SHEET_MODE", "test")).strip().lower() or "test"
    if mode not in ("test", "live"):
        msg = f"SIM_SHEET_MODE 只能是 test 或 live（目前是 {mode}），請修正 Streamlit 密鑰；這段期間不會寫入任何地方"
        return ledger.ReadOnlyStore(MemoryStore([HEADER]), msg), "", "test", msg
    try:
        sid, link = _sheet_target(folder, mode)
        # 每個瀏覽器分頁一個連線物件（googleapiclient 不保證跨執行緒安全）；建立時確認／延伸表頭
        store = session_store(st.session_state, (sid, mode), lambda: GoogleSheetStore(drive_and_sheets(*creds)[1], sid))
        return store, link, mode, None
    except Exception as e:  # noqa: BLE001 — 設定了試算表卻打不開：唯讀空表，動作一律拒絕，不落到示範資料
        msg = f"無法開啟試算表：{friendly(e)}；這段期間按買賣不會執行，請稍後重新整理"
        return ledger.ReadOnlyStore(MemoryStore([HEADER]), msg), "", mode, msg


# ── 動作 ────────────────────────────────────────────────

def handle(ev: dict, store, mode: str, now: datetime, holidays: set, groups: list) -> tuple[str | None, str | None]:
    """處理元件送回的一個動作，回傳 (成功訊息, 錯誤訊息)。"""
    today = now.date().isoformat()
    kind = ev.get("type")
    wrote = "已寫入試算表" if mode != "demo" else "示範模式，沒有寫入試算表"
    if kind == "day":
        st.session_state["sim_day"] = str(ev.get("day", ""))
        st.session_state.pop("sim_focus", None)
        return None, None
    if kind == "focus":
        code = str(ev.get("code", "")).strip().upper()
        if not prices.CODE.fullmatch(code):
            return None, f"股號格式不對：{code or '（空白）'}"
        st.session_state["sim_focus"] = code
        return None, (None if get_bars(code, today)["d"] else f"查不到 {code} 的股價資料")
    if kind == "buy":
        code = str(ev.get("code", "")).strip().upper()
        name = next((n for g in groups for c, n in g["items"] if c == code), "") or get_names().get(code, "")
        stop = ledger.parse_stop(ev.get("stop", ""))
        t = ledger.buy(store, code, name, signals.tags_for(groups, code), str(ev.get("note", "")), now,
                       get_bars(code, today) if name else None, *industry_of(code), stop=stop, holidays=holidays)
        fill = _md(next_trading_day(t.click, holidays))
        stop_msg = "" if stop is None else f"，停損 {stop:g} 同日起生效"
        return f"已買入 {code} {name}：{fill}開盤價成交{stop_msg}，{wrote}", None
    if kind == "stop":
        click, _, code = str(ev.get("id", "")).partition("|")
        bars = prices.fetch_bars(code, today, token=secret("FINMIND_TOKEN"))  # 改停損抓最新的，不用快取
        t = ledger.set_stop(store, (click, code), ledger.parse_stop(ev.get("stop", "")), now, holidays,
                            bars if bars["d"] else None)
        if stop_exit(t):
            ret = "" if t.ret is None else f"，報酬率 {t.ret:+.2f}%"
            return (f"{code} {t.name} 的原停損 {t.stop:g} 已在 {_md(t.sell_date)}觸發：以 {t.sell_price:g} 出場{ret}，"
                    f"停損沒有修改，{wrote}"), None
        if t.stop is None:
            return f"已清除 {code} {t.name} 的停損，{wrote}", None
        return f"已設定 {code} {t.name} 停損 {t.stop:g}，{_md(t.stop_from)}起生效，{wrote}", None
    if kind in ("cancel", "sell"):
        click, _, code = str(ev.get("id", "")).partition("|")
        if kind == "cancel":
            ledger.cancel(store, (click, code), now, holidays)
            return f"已取消 {code} 的買入，{'試算表那一列已刪除' if mode != 'demo' else '示範模式'}", None
        bars = prices.fetch_bars(code, today, token=secret("FINMIND_TOKEN"))  # 賣出抓最新的，不用快取
        t = ledger.sell(store, (click, code), str(ev.get("note", "")), now, holidays, bars if bars["d"] else None)
        if stop_exit(t):
            ret = "" if t.ret is None else f"，報酬率 {t.ret:+.2f}%"
            return f"{code} {t.name} 的停損 {t.stop:g} 已在 {_md(t.sell_date)}觸發：以 {t.sell_price:g} 出場{ret}，{wrote}", None
        if t.sell_price is None:
            return f"已賣出 {code} {t.name}：{_md(t.sell_date)}收盤價出來後自動補上，{wrote}", None
        ret = "" if t.ret is None else f"，報酬率 {t.ret:+.2f}%"
        return f"已賣出 {code} {t.name}：{_md(t.sell_date)}收盤 {t.sell_price:g}{ret}，{wrote}", None
    if kind == "reset":
        if mode == "live":
            raise ledger.LedgerError("正式模式不能重置")
        ledger.reset(store)
        return ("測試資料已清空" if mode == "test" else "示範資料已清空"), None
    return None, None


# ── 頁面 ────────────────────────────────────────────────

st.markdown("""
<style>
.block-container {max-width: none; padding-left: .6rem !important; padding-right: .6rem !important; padding-bottom: 0 !important;}
.stApp [data-testid="stElementContainer"]:has(style) {display: none;}  /* 只放 CSS 的區塊不佔空間 */
</style>
""", unsafe_allow_html=True)

now = datetime.now(TPE)
today = now.date().isoformat()
holidays = get_holidays(now.year - 1) | get_holidays(now.year) | get_holidays(now.year + 1)
store, sheet_url, mode, error = open_sheet()
notice = None

dates = signals.available_dates(REPO)
day = st.session_state.get("sim_day")
ev = st.session_state.get("sim_desk")
wrote = False
if ledger.should_handle(ev, st.session_state.get("sim_seq", 0)):
    st.session_state["sim_seq"] = ev["seq"]
    wrote = ev.get("type") in ("buy", "sell", "cancel", "reset", "stop")
    if ev.get("type") == "day":
        day = str(ev.get("day", ""))
    day = day if day in dates else (dates[0] if dates else today)
    try:
        notice, err = handle(ev, store, mode, now, holidays, signals.load_groups(REPO, day))
        error = err or error
    except ledger.LedgerError as e:
        error = str(e)
    except Exception as e:  # noqa: BLE001 — 寫入失敗要顯示，不能顯示「已寫入」
        error = friendly(e)
day = day if day in dates else (dates[0] if dates else today)
st.session_state["sim_day"] = day

groups = signals.load_groups(REPO, day)
changes = get_changes()
for g in groups:
    g["items"] = [[c, n, round(changes[c], 2) if c in changes else None] for c, n in g["items"]]

# 試算表讀取結果記 20 秒（點個股看 K 線不必每次讀）；有寫入動作就重讀。只有真的重讀時才順便補價格。
memo = st.session_state.setdefault("sim_memo", Memo(ttl=20))
if wrote:
    memo.invalidate()
fresh = []


def read_trades():
    fresh.append(1)
    return ledger.load_trades(store, today)


trades, views = [], []
try:
    trades = memo.get((mode, sheet_url, today), read_trades)
    # 補價：待開盤已開盤、待收盤，或停損單用（快取的）K 棒看得出已觸發 → 才重讀寫入
    if fresh and any(ledger.needs_price(t, now, holidays)
                     or (ledger.needs_stop_check(t) and stop_hit(t, get_bars(t.code, today))) for t in trades):
        if ledger.refresh_prices(store, now, holidays, lambda c: get_bars(c, today)):
            trades = memo.get((mode, sheet_url, today), read_trades, force=True)
    # 產業或產業鏈空白、而且現在查得到的列（手動加的、買進時資料源剛好失敗的）順便補上；查不到的不重讀
    if fresh and any(ledger.needs_industry(t, industry_of) for t in trades):
        if ledger.fill_industry(store, today, industry_of):
            trades = memo.get((mode, sheet_url, today), read_trades, force=True)
    # 試算表手動填了停損價、生效日空白 → 補成下一個交易日
    if fresh and any(not t.locked and t.stop is not None and not t.stop_from and t.sell_price is None for t in trades):
        if ledger.fill_stop_from(store, today, holidays):
            trades = memo.get((mode, sheet_url, today), read_trades, force=True)
    bars_by_code = {t.code: get_bars(t.code, today) for t in trades if t.sell_date is None}
    views = ledger.trade_views(trades, {c: b for c, b in bars_by_code.items() if b["d"]}, now, holidays)
except Exception as e:  # noqa: BLE001 — 讀不到或資料怪：顯示錯誤，頁面照常
    memo.invalidate()
    error = error or (str(e) if isinstance(e, ledger.LedgerError) else friendly(e))

focus_code = st.session_state.get("sim_focus") or next((g["items"][0][0] for g in groups if g["items"]), None)
focus = None
if focus_code:
    name = next((n for g in groups for c, n, _ in g["items"] if c == focus_code), "") or get_names().get(focus_code, "")
    focus = {"code": focus_code, "name": name, "tags": signals.tags_for(groups, focus_code),
             "bars": get_bars(focus_code, today)}

sim_desk({
    "mode": mode, "sheet_url": sheet_url, "today": today,
    "next_open": next_trading_day(today, holidays), "sell_date": sell_target_date(now, holidays),
    "dates": dates, "day": day, "groups": groups, "trades": views, "focus": focus,
    "industries": {c: i for c in {it[0] for g in groups for it in g["items"]} | ({focus_code} if focus_code else set())
                   if (i := get_industries().get(c))},
    "notice": notice, "error": error, "ack": st.session_state.get("sim_seq", 0),
})
