"""模擬下單的市場資料：日 K、股票名稱、休市日、當日漲跌幅。只用 stdlib 連網，失敗一律回傳空值、不拋例外。

- 日 K：FinMind TaiwanStockPrice（量換成張）；失敗或沒資料改用 yfinance（有裝才用）。
- 名稱：FinMind TaiwanStockInfo。
- 休市日：證交所年度開休市表（date=YYYY0101 指定年份）。
- 漲跌幅：證交所 STOCK_DAY_ALL＋櫃買 mainboard 收盤行情。
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import date, timedelta

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_HOLIDAY_URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
TWSE_DAY_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_CLOSE_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
TIMEOUT = 20
CODE = re.compile(r"\d{4,6}[A-Z]?")


def _get_json(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _empty() -> dict:
    return {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []}


def _finmind(dataset: str, token: str = "", **params):
    q = urllib.parse.urlencode({"dataset": dataset, **params})
    return _get_json(f"{FINMIND_URL}?{q}", {"Authorization": f"Bearer {token}"} if token else None)


def _finmind_bars(code: str, start: str, end: str, token: str) -> dict:
    data = _finmind("TaiwanStockPrice", token, data_id=code, start_date=start, end_date=end).get("data") or []
    out, seen = _empty(), set()
    for r in sorted(data, key=lambda r: r.get("date", "")):
        try:
            d, o, v = str(r["date"])[:10], float(r["open"]), float(r["Trading_Volume"])
            h, l, c = float(r["max"]), float(r["min"]), float(r["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if o <= 0 or v <= 0 or d in seen:
            continue
        seen.add(d)
        for k, x in zip("dohlcv", (d, o, h, l, c, round(v / 1000))):
            out[k].append(x)
    return out


def _yf_bars(code: str, start: str, end: str) -> dict | None:
    try:
        import yfinance as yf
    except ImportError:
        return None
    stop = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    for sym in (f"{code}.TW", f"{code}.TWO"):
        try:
            df = yf.download(sym, start=start, end=stop, auto_adjust=False, progress=False, multi_level_index=False)
        except Exception:  # noqa: BLE001
            continue
        if df is None or df.empty:
            continue
        out = _empty()
        for idx, r in df.iterrows():
            o, v = float(r["Open"]), float(r["Volume"])
            if o <= 0 or v <= 0 or o != o:
                continue
            for k, x in zip("dohlcv", (idx.strftime("%Y-%m-%d"), o, float(r["High"]), float(r["Low"]),
                                         float(r["Close"]), round(v / 1000))):
                out[k].append(x)
        if out["d"]:
            return out
    return None


def fetch_bars(code: str, end: str, years: int = 5, token: str = "") -> dict:
    """日 K（d/o/h/l/c/v 各一個 list，日期由舊到新，量單位：張）；都抓不到回傳空 list。"""
    if not CODE.fullmatch(code or ""):
        return _empty()
    start = (date.fromisoformat(end) - timedelta(days=years * 365 + 120)).isoformat()
    try:
        bars = _finmind_bars(code, start, end, token)
        if bars["d"]:
            return bars
    except Exception:  # noqa: BLE001 — 限流、斷線、格式錯都改走備援
        pass
    return _yf_bars(code, start, end) or _empty()


def fetch_names(token: str = "") -> dict[str, str]:
    try:
        data = _finmind("TaiwanStockInfo", token).get("data") or []
    except Exception:  # noqa: BLE001
        return {}
    return {str(r["stock_id"]): str(r["stock_name"]) for r in data if r.get("stock_id") and r.get("stock_name")}


def _is_closed(name: str, desc: str) -> bool:
    # 「春節前最後交易日」的說明會提到「X 日市場無交易」，所以開始／最後交易、補行上班要先排除。
    text = f"{name} {desc}"
    if any(w in name for w in ("開始交易", "最後交易", "補行上班")):
        return False
    if "市場無交易" in text:
        return True
    return ("放假" in text or "補假" in text) and not any(w in text for w in ("開始交易", "最後交易", "補行上班"))


def fetch_holidays(year: int) -> set[str]:
    try:
        obj = _get_json(f"{TWSE_HOLIDAY_URL}?response=json&date={year}0101")
    except Exception:  # noqa: BLE001
        return set()
    if str(obj.get("stat", "")).lower() not in ("ok", "success"):
        return set()
    out = set()
    for row in obj.get("data") or []:
        if isinstance(row, (list, tuple)) and len(row) >= 3 and str(row[0]).startswith(str(year)):
            if _is_closed(str(row[1]), str(row[2])):
                out.add(str(row[0])[:10])
    return out


def _pct(close: str, change: str) -> float | None:
    try:
        c, ch = float(str(close).replace(",", "").strip()), float(str(change).replace(",", "").strip())
    except ValueError:
        return None
    base = c - ch
    return ch / base * 100 if base > 0 else None


def fetch_changes() -> dict[str, float]:
    """今天（最近一個交易日）各股漲跌幅 %；一個市場失敗就只回傳另一個。"""
    out: dict[str, float] = {}
    for url, code_key, close_key in ((TWSE_DAY_ALL_URL, "Code", "ClosingPrice"),
                                     (TPEX_CLOSE_URL, "SecuritiesCompanyCode", "Close")):
        try:
            rows = _get_json(url)
        except Exception:  # noqa: BLE001
            continue
        for r in rows if isinstance(rows, list) else []:
            code = str(r.get(code_key, "")).strip()
            pct = _pct(r.get(close_key, ""), r.get("Change", ""))
            if code and pct is not None:
                out[code] = pct
    return out
