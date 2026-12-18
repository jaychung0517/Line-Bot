"""模擬下單的市場資料：日 K、股票名稱、休市日、當日漲跌幅。只用 stdlib 連網，失敗一律回傳空值、不拋例外。

- 日 K：FinMind TaiwanStockPrice（量換成張）；失敗或沒資料改用 yfinance（有裝才用）。
  FinMind 還沒有最近一個收盤日（上櫃常晚好幾個小時）→ 用證交所／櫃買中心的每日收盤行情補上那一根。
- 名稱：FinMind TaiwanStockInfo。
- 休市日：證交所年度開休市表（date=YYYY0101 指定年份）。
- 漲跌幅：證交所 STOCK_DAY_ALL＋櫃買 mainboard 收盤行情。
"""
from __future__ import annotations

import json
import re
import time as time_module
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
# 櫃買中心上櫃股票每日收盤行情：網址的日期不管用，一律回傳最近一個交易日，要看回傳的 date 才知道是哪一天
TPEX_DAY_QUOTES_URL = ("https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php"
                       "?l=zh-tw&d={}&o=json")
TIMEOUT = 20
TPEX_TIMEOUT = 10   # 櫃買中心網站常逾時（2026-12-16 實測 525、49 秒）；側邊欄漲跌幅等太久頁面會卡住
CODE = re.compile(r"\d{4,6}[A-Z]?")
TPE = ZoneInfo("Asia/Taipei")
CLOSE_SETTLED = time(14, 30)   # 這之前「今天」那根 K 棒可能是盤中的，不能當收盤價


def _get_json(url: str, headers: dict | None = None, timeout: float = TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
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
            return _drop_intraday(_add_exchange_bar(bars, code, end, now), now)
    except Exception:  # noqa: BLE001 — 限流、斷線、格式錯都改走備援
        pass
    return _drop_intraday(_yf_bars(code, start, end) or _empty(), now)


# ── 交易所每日收盤行情：補 FinMind 還沒更新的最近一根 ─────────────
# {(市場, 日期): (到期時間, 表)}；表是 {代碼: (開, 高, 低, 收, 張)}，None＝抓失敗。整個市場一次抓、各股共用。
_DAY_TABLES: dict[tuple[str, str], tuple[float, dict | None]] = {}
_TABLE_TTL, _PENDING_TTL, _FAILED_TTL = 6 * 3600, 300, 600


def _num(x) -> float | None:
    try:
        v = float(str(x).replace(",", "").strip())
    except ValueError:
        return None
    return v if v > 0 else None


def _quote_table(fields: list, rows: list, names: tuple[str, ...]) -> dict[str, tuple]:
    """names＝(代號, 開, 高, 低, 收, 成交股數) 的欄名；沒成交（-- 或 0）的不算一根 K 棒。"""
    idx = [fields.index(n) for n in names]
    out = {}
    for r in rows:
        vals = [_num(r[i]) for i in idx[1:]]
        if None not in vals:
            o, h, l, c, v = vals
            out[str(r[idx[0]]).strip()] = (o, h, l, c, round(v / 1000))
    return out


def _twse_day_table(day: date) -> dict[str, tuple]:
    """上市某一天的收盤行情；那天沒開盤（假日）回傳 {}。"""
    data = _get_json(TWSE_CLOSE_REPORT_URL.format(day.strftime("%Y%m%d")))
    if not isinstance(data, dict) or data.get("stat") != "OK":
        return {}
    names = ("證券代號", "開盤價", "最高價", "最低價", "收盤價", "成交股數")
    for t in data.get("tables") or []:
        if set(names) <= set(t.get("fields") or []):
            return _quote_table(t["fields"], t.get("data") or [], names)
    return {}


def _tpex_day_table(day: date) -> dict[str, tuple]:
    """上櫃某一天的收盤行情；回傳的不是那一天（還沒出、或那天沒開盤）就當沒有。"""
    data = _get_json(TPEX_DAY_QUOTES_URL.format(f"{day.year - 1911}/{day:%m/%d}"))
    if not isinstance(data, dict) or str(data.get("date")) != day.strftime("%Y%m%d"):
        return {}
    names = ("代號", "開盤", "最高", "最低", "收盤", "成交股數")
    out = {}
    for t in data.get("tables") or []:
        if set(names) <= set(t.get("fields") or []):
            out.update(_quote_table(t["fields"], t.get("data") or [], names))
    return out


def _day_table(market: str, day: date, today: date) -> dict | None:
    """快取過的單日行情；抓失敗回傳 None（10 分鐘內不重抓：櫃買網站掛掉時一次要等 20 秒逾時）。今天的空表可能只是還沒出，5 分鐘後再試。"""
    key, clock = (market, day.isoformat()), time_module.monotonic()
    hit = _DAY_TABLES.get(key)
    if hit and hit[0] > clock:
        return hit[1]
    try:
        table = (_twse_day_table if market == "twse" else _tpex_day_table)(day)
        ttl = _TABLE_TTL if table or day < today else _PENDING_TTL
    except Exception:  # noqa: BLE001 — 交易所網站常逾時，抓不到就照 FinMind 原樣
        table, ttl = None, _FAILED_TTL
    if len(_DAY_TABLES) > 20:
        _DAY_TABLES.clear()
    _DAY_TABLES[key] = (clock + ttl, table)
    return table


def _last_close_day(now: datetime | None, end: str) -> date:
    """最近一個收盤日（14:30 後才算今天；週末往前推）；不超過 end。"""
    now = (now or datetime.now(TPE)).astimezone(TPE)
    d = now.date() if now.time() >= CLOSE_SETTLED else now.date() - timedelta(days=1)
    d = min(d, date.fromisoformat(end))
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _add_exchange_bar(bars: dict, code: str, end: str, now: datetime | None) -> dict:
    """FinMind 少了最近一個收盤日 → 從交易所行情補上那一根。

    中間還有別的交易日也缺（證交所那天有行情）就不補，免得 K 棒出現缺口、停損漏看一天；
    中間只是假日（證交所說沒資料）照補。抓不到或查無此股就照 FinMind 原樣。
    """
    target, last = _last_close_day(now, end), date.fromisoformat(bars["d"][-1])
    if last >= target:
        return bars
    today = (now or datetime.now(TPE)).astimezone(TPE).date()
    gap = [last + timedelta(days=i) for i in range(1, (target - last).days)]
    gap = [d for d in gap if d.weekday() < 5]
    if len(gap) > 3:
        return bars
    for d in gap:
        if _day_table("twse", d, today) != {}:  # 那天有開盤（FinMind 也缺）或抓失敗 → 不補
            return bars
    for market in ("twse", "tpex"):
        row = (_day_table(market, target, today) or {}).get(code)
        if row:
            for k, x in zip("dohlcv", (target.isoformat(), *row)):
                bars[k].append(x)
            return bars
    return bars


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


def _twse_close_report(now: datetime | None = None) -> tuple[str | None, dict[str, float]]:
    """上市各股最近一個收盤日的漲跌幅與那一天（YYYY-MM-DD）：14:30 前從前一天起找，往回最多 5 個平日
    （假日回「沒有資料」就再往前）；連線失敗回 (None, {})。"""
    now = (now or datetime.now(TPE)).astimezone(TPE)
    d = now.date() if now.time() >= CLOSE_SETTLED else now.date() - timedelta(days=1)
    tried = 0
    while tried < 5:
        if d.weekday() < 5:
            tried += 1
            try:
                got = _close_report_changes(_get_json(TWSE_CLOSE_REPORT_URL.format(d.strftime("%Y%m%d"))))
            except Exception:  # noqa: BLE001 — 被擋或斷線就不再試，改用 openapi
                return None, {}
            if got:
                return d.isoformat(), got
        d -= timedelta(days=1)
    return None, {}


def _roc_iso(s) -> str | None:
    """民國日期「1151216」或「115/12/16」→ 2026-12-16；認不出來回 None。"""
    m = re.fullmatch(r"(\d{2,3})/?(\d{2})/?(\d{2})", str(s or "").strip())
    return f"{int(m[1]) + 1911:04d}-{m[2]}-{m[3]}" if m else None


def _openapi_changes(rows, code_key: str, close_key: str) -> tuple[str | None, dict[str, float]]:
    """openapi 的收盤列表 → (資料日期, {代碼: 漲跌幅 %})；日期取第一列的 Date。"""
    rows = rows if isinstance(rows, list) else []
    out = {}
    for r in rows:
        code = str(r.get(code_key, "")).strip()
        pct = _pct(r.get(close_key, ""), r.get("Change", ""))
        if code and pct is not None:
            out[code] = pct
    return (_roc_iso(rows[0].get("Date")) if rows and isinstance(rows[0], dict) else None), out


def twse_changes(now: datetime | None = None) -> tuple[str | None, dict[str, float]]:
    """上市漲跌幅與資料日期：優先用每日收盤行情（收盤後就更新），抓不到才用 openapi（常晚到隔天）。"""
    day, out = _twse_close_report(now)
    if out:
        return day, out
    try:
        return _openapi_changes(_get_json(TWSE_DAY_ALL_URL), "Code", "ClosingPrice")
    except Exception:  # noqa: BLE001
        return None, {}


def _tpex_page_changes(data) -> tuple[str | None, dict[str, float]]:
    """櫃買每日收盤行情網頁版 → (資料日期, {代碼: 漲跌幅 %})；漲跌欄是「+0.10」「-2.20 」，沒成交「---」、除權息等文字不比較。"""
    if not isinstance(data, dict):
        return None, {}
    d = str(data.get("date") or "")
    day = f"{d[:4]}-{d[4:6]}-{d[6:8]}" if re.fullmatch(r"\d{8}", d) else None
    out = {}
    for t in data.get("tables") or []:
        f = t.get("fields") or []
        if not {"代號", "收盤", "漲跌"} <= set(f):
            continue
        ic, ip, ich = f.index("代號"), f.index("收盤"), f.index("漲跌")
        for r in t.get("data") or []:
            if (pct := _pct(r[ip], r[ich])) is not None:
                out[str(r[ic]).strip()] = pct
    return day, out


def tpex_changes(day: str | None = None) -> dict[str, float]:
    """上櫃漲跌幅：openapi 抓不到或不是 day 那天，改用收盤行情網頁版（兩個都是櫃買中心、常逾時，各等 TPEX_TIMEOUT 秒）。

    day＝證交所那份的日期；上櫃資料是別天的就不用（寧可顯示「—」也不要拿前一天的漲跌幅充數）。day 是 None 時不比對。
    """
    today = datetime.now(TPE).date()
    sources = ((TPEX_CLOSE_URL, lambda x: _openapi_changes(x, "SecuritiesCompanyCode", "Close")),
               (TPEX_DAY_QUOTES_URL.format(f"{today.year - 1911}/{today:%m/%d}"), _tpex_page_changes))
    for url, parse in sources:
        try:
            got_day, got = parse(_get_json(url, timeout=TPEX_TIMEOUT))
        except Exception:  # noqa: BLE001
            continue
        if got and (day is None or got_day is None or got_day == day):
            return got
    return {}


def fetch_changes(now: datetime | None = None) -> dict[str, float]:
    """最近一個收盤日各股漲跌幅 %（上市＋上櫃）；一個市場失敗就只回傳另一個。"""
    day, out = twse_changes(now)
    return {**out, **tpex_changes(day)}
