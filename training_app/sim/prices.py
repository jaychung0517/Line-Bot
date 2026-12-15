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
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_HOLIDAY_URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
TWSE_DAY_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_CLOSE_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
# 證交所每日收盤行情：收盤後約 14:00 就更新；openapi STOCK_DAY_ALL 常到晚上甚至隔天才更新（2026-12-15 19:30 還是前一天）
TWSE_CLOSE_REPORT_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={}&type=ALLBUT0999&response=json"
TIMEOUT = 20
CODE = re.compile(r"\d{4,6}[A-Z]?")
TPE = ZoneInfo("Asia/Taipei")
CLOSE_SETTLED = time(14, 30)   # 這之前「今天」那根 K 棒可能是盤中的，不能當收盤價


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


def _drop_intraday(bars: dict, now: datetime | None) -> dict:
    now = (now or datetime.now(TPE)).astimezone(TPE)
    if bars["d"] and bars["d"][-1] == now.date().isoformat() and now.time() < CLOSE_SETTLED:
        for k in "dohlcv":
            bars[k] = bars[k][:-1]
    return bars


def fetch_bars(code: str, end: str, years: int = 5, token: str = "", now: datetime | None = None) -> dict:
    """日 K（d/o/h/l/c/v 各一個 list，日期由舊到新，量單位：張）；都抓不到回傳空 list。

    14:30 前不收「今天」那根（備援來源盤中會給未收盤的 K 棒，存成賣出價就錯了）。
    """
    if not CODE.fullmatch(code or ""):
        return _empty()
    start = (date.fromisoformat(end) - timedelta(days=years * 365 + 120)).isoformat()
    try:
        bars = _finmind_bars(code, start, end, token)
        if bars["d"]:
            return _drop_intraday(bars, now)
    except Exception:  # noqa: BLE001 — 限流、斷線、格式錯都改走備援
        pass
    return _drop_intraday(_yf_bars(code, start, end) or _empty(), now)


# 產業分類：規則與 research_v2/mainline/events.load_industry 相同（研究的「主流產業熱度」用同一套），
# 這裡用 dict 實作、不引入 pandas。
_IND_EXCLUDE = {"ETF", "上櫃指數股票型基金(ETF)", "上櫃ETF", "所有證券", "創新板股票", "創新版股票", "存託憑證",
                "Index", "ETN", "指數投資證券(ETN)", "受益證券", "大盤"}
_IND_RENAME = {"其他電子類": "其他電子業", "數位雲端類": "數位雲端", "居家生活類": "居家生活", "綠能環保類": "綠能環保",
               "運動休閒類": "運動休閒", "電子通路類": "電子通路業", "農業科技業": "農業科技", "觀光事業": "觀光餐旅",
               "金融業": "金融保險"}
_IND_PARENT = {"電子工業"}


def industry_map(rows: list[dict]) -> dict[str, str]:
    """TaiwanStockInfo → {代碼: 產業}。有細類時去掉母類「電子工業」；上市櫃列優先、最新日期優先、同日優先非「其他」。
    只有排除類別（ETF、存託憑證…）的代碼：含 ETF 的寫「ETF」，其他照原名。"""
    by: dict[str, list[dict]] = {}
    for r in rows:
        code, cat = str(r.get("stock_id") or ""), str(r.get("industry_category") or "").strip()
        if code and cat:
            by.setdefault(code, []).append({**r, "cat": _IND_RENAME.get(cat, cat)})
    out = {}
    for code, rs in by.items():
        keep = [r for r in rs if r["cat"] not in _IND_EXCLUDE]
        if not keep:
            out[code] = "ETF" if any("ETF" in r["cat"] for r in rs) else rs[0]["cat"]
            continue
        if any(r["cat"] not in _IND_PARENT for r in keep):
            keep = [r for r in keep if r["cat"] not in _IND_PARENT]
        best = max(keep, key=lambda r: (r.get("type") in ("twse", "tpex"), str(r.get("date") or ""), r["cat"] != "其他"))
        out[code] = best["cat"]
    return out


def fetch_stock_info(token: str = "") -> tuple[dict[str, str], dict[str, str]]:
    """（{代碼: 名稱}, {代碼: 產業}）；抓不到回傳兩個空 dict。"""
    try:
        data = _finmind("TaiwanStockInfo", token).get("data") or []
    except Exception:  # noqa: BLE001
        return {}, {}
    names = {str(r["stock_id"]): str(r["stock_name"]) for r in data if r.get("stock_id") and r.get("stock_name")}
    return names, industry_map(data)


def fetch_names(token: str = "") -> dict[str, str]:
    return fetch_stock_info(token)[0]


def _is_closed(name: str, desc: str) -> bool:
    # 「春節前最後交易日」的說明會提到「X 日市場無交易」，所以開始／最後交易、補行上班要先排除。
    text = f"{name} {desc}"
    if any(w in name for w in ("開始交易", "最後交易", "補行上班")):
        return False
    if "市場無交易" in text:
        return True
    return ("放假" in text or "補假" in text) and not any(w in text for w in ("開始交易", "最後交易", "補行上班"))


def holiday_table(year: int) -> set[str] | None:
    """證交所該年休市日；抓不到回傳 None，該年表還沒公布回傳空集合（兩者要分開快取）。"""
    try:
        obj = _get_json(f"{TWSE_HOLIDAY_URL}?response=json&date={year}0101")
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(obj, dict) or str(obj.get("stat", "")).lower() not in ("ok", "success"):
        return None
    out = set()
    for row in obj.get("data") or []:
        if isinstance(row, (list, tuple)) and len(row) >= 3 and str(row[0]).startswith(str(year)):
            if _is_closed(str(row[1]), str(row[2])):
                out.add(str(row[0])[:10])
    return out


def fetch_holidays(year: int) -> set[str]:
    """同 holiday_table，抓不到時回傳空集合（只跳過週末）。"""
    return holiday_table(year) or set()


def _pct(close: str, change: str) -> float | None:
    try:
        c, ch = float(str(close).replace(",", "").strip()), float(str(change).replace(",", "").strip())
    except ValueError:
        return None
    base = c - ch
    return ch / base * 100 if base > 0 else None


def _close_report_changes(data) -> dict[str, float]:
    """每日收盤行情（MI_INDEX）→ {代碼: 漲跌幅 %}；漲跌欄是「<p style= color:red>+</p>」這類 HTML，X＝除權息不比較。"""
    if not isinstance(data, dict) or data.get("stat") != "OK":
        return {}
    for t in data.get("tables") or []:
        f = t.get("fields") or []
        if not {"證券代號", "收盤價", "漲跌(+/-)", "漲跌價差"} <= set(f):
            continue
        ic, ip, isg, idf = f.index("證券代號"), f.index("收盤價"), f.index("漲跌(+/-)"), f.index("漲跌價差")
        out = {}
        for r in t.get("data") or []:
            sign = str(r[isg])
            if "X" in sign:
                continue
            try:
                diff = float(str(r[idf]).replace(",", "")) * (-1 if "-" in sign else 1)
            except ValueError:
                continue
            if (pct := _pct(r[ip], str(diff))) is not None:
                out[str(r[ic]).strip()] = pct
        return out
    return {}


def _twse_close_report(now: datetime | None = None) -> dict[str, float]:
    """上市各股最近一個收盤日的漲跌幅：14:30 前從前一天起找，往回最多 5 個平日（假日回「沒有資料」就再往前）；連線失敗回 {}。"""
    now = (now or datetime.now(TPE)).astimezone(TPE)
    d = now.date() if now.time() >= CLOSE_SETTLED else now.date() - timedelta(days=1)
    tried = 0
    while tried < 5:
        if d.weekday() < 5:
            tried += 1
            try:
                got = _close_report_changes(_get_json(TWSE_CLOSE_REPORT_URL.format(d.strftime("%Y%m%d"))))
            except Exception:  # noqa: BLE001 — 被擋或斷線就不再試，改用 openapi
                return {}
            if got:
                return got
        d -= timedelta(days=1)
    return {}


def fetch_changes(now: datetime | None = None) -> dict[str, float]:
    """最近一個收盤日各股漲跌幅 %。上市優先用每日收盤行情（收盤後就更新），抓不到才用 openapi；一個市場失敗就只回傳另一個。"""
    out: dict[str, float] = _twse_close_report(now)
    sources = [] if out else [(TWSE_DAY_ALL_URL, "Code", "ClosingPrice")]
    for url, code_key, close_key in sources + [(TPEX_CLOSE_URL, "SecuritiesCompanyCode", "Close")]:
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
