import os
import time
import pickle
import datetime
import json
from pathlib import Path
import requests
import numpy as np
import pandas as pd
import yfinance as yf

from crt_tbs import CRTConfig, detect_crt_tbs
from momentum_strategy import detect_momentum
from snapshot_store import save_snapshot

# 老余破底翻（標準／ICT／互換）：獨立模組 laoyu_shadow.py，出錯不影響選股。拆開時刪除標有「老余」的幾段即可。
try:
    import laoyu_shadow
except Exception as _e:  # noqa: BLE001
    print(f"[老余破底翻] 停用：{_e}")
    laoyu_shadow = None

SCAN_DETAILS = {}
SCAN_CONFIRM_MODE = "close"
SNAPSHOT_BUFFER = []
SNAPSHOT_MIN_COVERAGE = float(os.getenv("SNAPSHOT_MIN_COVERAGE", "0.80"))

# ==========================================
# 0. 參數區 (想調整門檻改這裡就好)
# ==========================================
DATA_DELAY_MIN = 20          # 僅在即時行情失敗、退回 Yahoo 延遲資料時使用
MIN_PREV_VOL = 200_000       # 股票池預篩: 前一交易日成交量下限 (股)
MIN_VOL_5MA = 1_000_000      # 5 日均量下限 (股) = 1000 張
SURGE_RATIO = 2.0            # 爆量定義: 預估量(盤後為實際量)對昨量/5日均量/60日均量，任一項 >= 此倍數
LOW_POS_MAX = 0.35           # 低檔定義: 52 週區間位階 <= 35% (0=最低, 1=最高)
LOW_MA60_TOL = 1.05          # 低檔定義: 收盤 <= 60MA x 1.05
PATTERN_POS_MAX = 0.5        # 破底翻 / FVG 要求的位階上限
MIN_INTRADAY_STRENGTH = 0.5  # 收盤需在當日 (高-低) 區間的上半部
MAX_PER_SECTION = 15         # 每個區塊最多列出幾檔
SHOW_BREAKOUT = True         # 是否另外列出「高檔爆量突破」(僅參考)
YF_THREADS = 20              # yfinance 同時下載的執行緒數 (被 Yahoo 限流就調低)
MIS_BATCH = 150              # 證交所即時行情: 每次查詢檔數
MIS_SLEEP = 0.8              # 每批查詢間隔秒數 (太密集會被證交所擋)
CACHE_FILE = os.getenv("HISTORY_CACHE", "history_cache.pkl")  # 歷史 K 線當日快取
CACHE_VERSION = 4   # v4: 修正跨日增量更新失效造成的舊快取；舊版快取一律丟棄重建
CACHE_MIN_BARS = 252  # 52 週位階至少需要約 252 個交易日
CLOSED_NOTICE_FILE = os.getenv("CLOSED_NOTICE_FILE", "closed_notice_date.txt")
TWSE_HOLIDAY_URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
UNIVERSE_SOURCE_STATUS = {}
STOCK_POOL_CACHE_FILE = os.getenv("STOCK_POOL_CACHE_FILE", "stock_pool_cache.json")
UNIVERSE_NOTE = ""

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
MIS_HOME = "https://mis.twse.com.tw/stock/index.jsp"
MIS_API = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"


def now_tw() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) \
        + datetime.timedelta(hours=8)


# ==========================================
# 1. LINE 推播 (長訊息自動分段)
# ==========================================
LINE_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
LINE_USER_ID = os.getenv("LINE_USER_ID")


def split_message(text: str, limit: int = 4500) -> list:
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            parts.append(cur.rstrip("\n"))
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur.rstrip("\n"))
    return parts


def send_line_push(message: str) -> bool:
    """發送 LINE 訊息；只有所有分段都成功時才回傳 True。"""
    if not LINE_ACCESS_TOKEN or not LINE_USER_ID:
        print("[警告] LINE 密鑰未設定，略過推播。請檢查 GitHub Secrets！")
        return False
    url = "https://api.line.me/v2/bot/message/push"
    headers = {
        "Authorization": f"Bearer {LINE_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    all_ok = True
    for part in split_message(message):
        payload = {"to": LINE_USER_ID, "messages": [{"type": "text", "text": part}]}
        try:
            res = requests.post(url, headers=headers, json=payload, timeout=15)
            print("LINE 推播回應碼:", res.status_code)
            if res.status_code != 200:
                all_ok = False
                print("LINE 錯誤訊息:", res.text)
        except Exception as e:
            all_ok = False
            print(f"LINE 推播發送失敗: {e}")
    return all_ok


def get_market_closure_reason(tw_now: datetime.datetime):
    """回傳今日休市原因；先判斷週末，平日查 TWSE 官方年度休市表。

    若官方日曆暫時無法取得，回傳 None，避免把 API 故障誤認為休市。
    """
    if tw_now.weekday() >= 5:
        return "週末休市"

    year = tw_now.year
    # 要指定年份：不帶 date 時證交所在 12 月就回傳明年的表，今年 12 月的休市日（如 12/25）會查不到
    params = {"response": "json", "date": f"{year}0101", "_": str(int(time.time()))}
    try:
        res = requests.get(TWSE_HOLIDAY_URL, params=params, headers=HEADERS, timeout=12)
        res.raise_for_status()
        obj = res.json()
        if str(obj.get("stat", "")).lower() not in ("ok", "success"):
            raise ValueError(f"官方休市日曆狀態異常：{obj.get('stat')}")
        rows = obj.get("data", [])
        today = tw_now.strftime("%Y-%m-%d")
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 3:
                continue
            date_text, name, description = (str(row[0]), str(row[1]), str(row[2]))
            if date_text != today:
                continue
            text_all = f"{name} {description}"
            # 官方表可能列出「新年開始交易日」等資訊列，不能一概視為休市；
            # 「春節前最後交易日」的說明會寫「X 日市場無交易」，所以要先排除開始／最後交易、補行上班。
            trading_words = ("開始交易", "最後交易", "補行上班")
            is_closed = not any(w in name for w in trading_words) and (
                "市場無交易" in text_all
                or (("放假" in text_all or "補假" in text_all) and not any(w in text_all for w in trading_words))
            )
            if is_closed:
                return name.strip() or description.strip() or "證交所公告休市"
            return None
        return None
    except Exception as e:
        print(f"無法取得 TWSE 官方休市日曆，將繼續正常行情檢查，避免誤判休市：{e}")
        return None


def notify_market_closed_once(tw_now: datetime.datetime, reason: str) -> bool:
    """每天最多成功推播一次；推播失敗不寫入標記，允許下次重試。"""
    today = tw_now.strftime("%Y-%m-%d")
    try:
        if os.path.exists(CLOSED_NOTICE_FILE):
            saved_date = Path(CLOSED_NOTICE_FILE).read_text(encoding="utf-8").strip()
            if saved_date == today:
                print(f"今日休市通知已成功推播過（{today}），本次不重複通知。")
                return True
    except Exception as e:
        print(f"讀取休市通知紀錄失敗，將嘗試推播：{e}")

    message = (
        f"📅【台股今日休市】{today}\n"
        f"原因：{reason}\n"
        "已略過選股掃描，未下載股票資料。"
    )
    print(message)
    if not send_line_push(message):
        print("休市通知推播未成功；不寫入日期標記，下次執行可重試。")
        return False
    try:
        Path(CLOSED_NOTICE_FILE).write_text(today, encoding="utf-8")
        print(f"已記錄今日休市通知成功：{today}")
    except Exception as e:
        # 若標記無法保存，下一次執行可能重複推播；日誌會明確指出。
        print(f"[警告] LINE 已推播，但無法保存休市通知日期：{e}")
    return True


# ==========================================
# 2. 股票池: 上市 + 上櫃全市場
# ==========================================
def _pick(row: dict, *keys):
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return v
    return None


def _to_float(x) -> float:
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return 0.0


def _valid_code(code: str) -> bool:
    # 4 碼純數字個股; 排除 00 開頭 ETF、91 開頭存託憑證
    return len(code) == 4 and code.isdigit() and not code.startswith(("00", "91"))


def _load_stock_pool_cache() -> dict:
    """讀取跨執行保留的股票池快取；損壞或不存在時回傳空字典。"""
    try:
        with open(STOCK_POOL_CACHE_FILE, "r", encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"讀取股票池快取失敗（忽略）：{e}")
        return {}


def _save_stock_pool_cache(cache: dict) -> None:
    """原子寫入股票池快取，避免執行中斷留下半份 JSON。"""
    tmp = f"{STOCK_POOL_CACHE_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(tmp, STOCK_POOL_CACHE_FILE)


def _request_stock_pool(source_name: str, url: str):
    """最多請求 3 次；只對網路/逾時與 HTTP 5xx 重試，等待 2、4 秒。"""
    for attempt in range(1, 4):
        try:
            res = requests.get(url, headers=HEADERS, timeout=20)
            if 500 <= res.status_code <= 599:
                raise requests.exceptions.HTTPError(
                    f"HTTP {res.status_code}（伺服器錯誤）", response=res
                )
            res.raise_for_status()
            rows = res.json()
            if not isinstance(rows, list) or not rows:
                raise ValueError("回傳格式非預期或資料為空；不屬於可重試的網路錯誤")
            return rows
        except (requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError) as e:
            retryable, error = True, e
        except requests.exceptions.HTTPError as e:
            retryable = bool(e.response is not None and 500 <= e.response.status_code <= 599)
            error = e
        except Exception as e:
            retryable, error = False, e

        if not retryable or attempt >= 3:
            print(f"{source_name} 第 {attempt}/3 次請求失敗：{error}")
            raise error
        wait_seconds = (2, 4)[attempt - 1]
        print(f"{source_name} 第 {attempt}/3 次請求失敗：{error}；{wait_seconds} 秒後重試")
        time.sleep(wait_seconds)
    raise RuntimeError(f"{source_name} 股票池請求失敗")


def _parse_stock_pool(rows: list, source_name: str, suffix: str,
                      ck: tuple, nk: tuple, vk: tuple) -> dict:
    """驗證並整理股票池；保留原本前一日成交量預篩條件。"""
    parsed_rows = 0
    stocks = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        code = str(_pick(r, *ck) or "").strip()
        if not _valid_code(code):
            continue
        parsed_rows += 1
        name = str(_pick(r, *nk) or code).strip()
        volume = _pick(r, *vk)
        if volume is not None and _to_float(volume) < MIN_PREV_VOL:
            continue
        stocks[code] = {"name": name, "suffix": suffix}
    if parsed_rows == 0:
        raise ValueError(f"{source_name} API 有回應，但找不到可辨識的股票代號欄位")
    return stocks


def fetch_universe() -> dict:
    """抓取上市/上櫃股票池；TPEx 失敗時優先使用最近一次成功快取。"""
    global UNIVERSE_SOURCE_STATUS, UNIVERSE_NOTE
    universe = {}
    UNIVERSE_SOURCE_STATUS = {}
    UNIVERSE_NOTE = ""
    cache = _load_stock_pool_cache()
    sources = [
        ("TWSE", "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", ".TW",
         ("Code", "證券代號"), ("Name", "證券名稱"), ("TradeVolume", "成交股數")),
        ("TPEx", "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", ".TWO",
         ("SecuritiesCompanyCode", "Code"), ("CompanyName", "Name"),
         ("TradingShares", "TradeVolume")),
    ]
    today = now_tw().strftime("%Y-%m-%d")

    for source_name, url, suffix, ck, nk, vk in sources:
        try:
            rows = _request_stock_pool(source_name, url)
            stocks = _parse_stock_pool(rows, source_name, suffix, ck, nk, vk)
            if not stocks:
                raise ValueError(f"{source_name} 驗證後股票名單為空")
            cache[source_name] = {"date": today, "stocks": stocks}
            try:
                _save_stock_pool_cache(cache)
                print(f"{source_name} 股票池快取已更新：{today}，{len(stocks)} 檔")
            except Exception as cache_error:
                print(f"[警告] {source_name} 股票池成功，但快取寫入失敗：{cache_error}")
            for code, info in stocks.items():
                universe[code] = (info["name"], info["suffix"])
            UNIVERSE_SOURCE_STATUS[source_name] = True
            print(f"{source_name} {suffix} 股票池：{len(stocks)} 檔；來源成功=True")
        except Exception as e:
            UNIVERSE_SOURCE_STATUS[source_name] = False
            print(f"取得股票池失敗 ({source_name}, {url})：{e}")
            if source_name == "TPEx":
                cached = cache.get("TPEx", {})
                cached_stocks = cached.get("stocks", {}) if isinstance(cached, dict) else {}
                cached_date = str(cached.get("date", "未知日期")) if isinstance(cached, dict) else "未知日期"
                restored = 0
                if isinstance(cached_stocks, dict):
                    for code, info in cached_stocks.items():
                        if not _valid_code(str(code)) or not isinstance(info, dict):
                            continue
                        if str(info.get("suffix") or ".TWO") != ".TWO":
                            continue
                        universe[str(code)] = (str(info.get("name") or code), ".TWO")
                        restored += 1
                if restored:
                    UNIVERSE_NOTE = f"⚠️ 上櫃名單使用快取：{cached_date}"
                    print(f"TPEx 改用最近成功快取：{cached_date}，{restored} 檔")
                else:
                    UNIVERSE_NOTE = "⚠️ 本次僅掃描上市：上櫃資料取得失敗，且沒有可用快取"
            print(f"{source_name} {suffix} 股票池來源成功={UNIVERSE_SOURCE_STATUS.get(source_name, False)}")
    return universe

def fetch_top_stocks_fallback() -> dict:
    """備援: 全市場名單抓不到時，退回證交所成交金額/成交量排行。"""
    universe = {}
    urls = [
        "https://www.twse.com.tw/rwd/zh/afterTrading/A112?response=json",
        "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX20?response=json",
    ]
    for url in urls:
        try:
            data = requests.get(url, headers=HEADERS, timeout=10).json()
            for row in data.get("data", []):
                code, name = str(row[1]).strip(), str(row[2]).strip()
                if _valid_code(code):
                    universe[code] = (name, ".TW")
        except Exception as e:
            print(f"備援排行抓取失敗 ({url}): {e}")
    print(f"備援股票池: {len(universe)} 檔")
    return universe


# ==========================================
# 3. 證交所即時行情 (MIS): 取得今日 K 棒
# ==========================================
def _num(x):
    """轉成正數; '-'、空值、0 都回傳 None。"""
    try:
        v = float(str(x).replace(",", ""))
        return v if v > 0 else None
    except Exception:
        return None


def _first_price(x):
    """五檔報價欄位形如 '105.0_106.0_' ，取第一個有效價。"""
    for p in str(x).split("_"):
        v = _num(p)
        if v:
            return v
    return None


def parse_mis_row(r: dict):
    o, h, l = _num(r.get("o")), _num(r.get("h")), _num(r.get("l"))
    close = _num(r.get("z"))                       # 最新成交價；沒有成交價不以買賣中價假造 K 棒
    lots = _num(r.get("v"))                        # 累計成交量，單位: 張
    date = str(r.get("d") or "").strip()           # 資料日期 YYYYMMDD
    prev_close = _num(r.get("y"))                  # 證交所提供的昨收，用來交叉驗證歷史資料是否過期
    if None in (o, h, l, close, lots) or len(date) != 8:
        return None
    return {"date": date, "open": o, "high": h, "low": l,
            "close": close, "volume": lots * 1000,  # 轉成股，和 Yahoo 單位一致
            "prev_close": prev_close}


def fetch_realtime(items: list) -> dict:
    """回傳 {代號: {date, open, high, low, close, volume}}"""
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["Referer"] = MIS_HOME
    try:
        session.get(MIS_HOME, timeout=10)          # 先取得 cookie
    except Exception as e:
        print(f"MIS 首頁連線失敗: {e}")

    result = {}
    raw_total, first_raw, first_msg = 0, None, None
    for i in range(0, len(items), MIS_BATCH):
        batch = items[i:i + MIS_BATCH]
        ex_ch = "|".join(
            f"{'tse' if info[1] == '.TW' else 'otc'}_{code}.tw" for code, info in batch
        )
        for attempt in range(3):
            try:
                res = session.get(
                    MIS_API,
                    params={"ex_ch": ex_ch, "json": "1", "delay": "0",
                            "_": int(time.time() * 1000)},
                    timeout=15,
                )
                payload = res.json()
                rows = payload.get("msgArray", [])
                raw_total += len(rows)
                if first_msg is None:
                    first_msg = payload.get("rtmessage")
                if rows and first_raw is None:
                    first_raw = rows[0]
                for r in rows:
                    code = str(r.get("c", "")).strip()
                    parsed = parse_mis_row(r)
                    if code and parsed:
                        result[code] = parsed
                break
            except Exception as e:
                print(f"MIS 第 {i // MIS_BATCH + 1} 批失敗 (第 {attempt + 1} 次): {e}")
                time.sleep(2)
        time.sleep(MIS_SLEEP)
    print(f"即時行情: 原始回傳 {raw_total} 筆，有效 {len(result)} 筆 (查詢 {len(items)} 檔)")
    if not result:   # 診斷用: 看證交所到底回了什麼
        print(f"即時行情診斷: rtmessage={first_msg}")
        print(f"即時行情診斷: 第一筆原始資料={str(first_raw)[:400]}")
    return result


def merge_today(df: pd.DataFrame, rt: dict) -> pd.DataFrame:
    """用即時行情覆蓋/補上今日 K 棒 (Yahoo 的今日殘缺 K 棒會被丟掉)。"""
    day = pd.Timestamp(rt["date"])
    df = df[df.index < day]
    row = pd.DataFrame(
        [{"Open": rt["open"], "High": rt["high"], "Low": rt["low"],
          "Close": rt["close"], "Volume": rt["volume"]}],
        index=[day],
    )
    return pd.concat([df, row])


# ==========================================
# 4. 盤中預估量 (U 型累積曲線)
# ==========================================
def market_mode(tw_now: datetime.datetime, delay: int = 0) -> tuple:
    """回傳 (是否在台股一般交易時段, 開盤後經過分鐘)；delay 不延長交易時段。"""
    if tw_now.weekday() >= 5:
        return False, 0
    msince = (tw_now.hour - 9) * 60 + tw_now.minute
    return (0 <= msince < 270), msince


def estimate_volume(df: pd.DataFrame, tw_now: datetime.datetime, delay: int) -> float:
    raw = float(df['Volume'].iloc[-1])
    is_est, msince = market_mode(tw_now, delay)
    # 最後一根必須是「今天」的 K 棒才做預估 (避免假日/未開盤誤判)
    if not is_est or df.index[-1].date() != tw_now.date():
        return raw

    minutes = max(5, min(msince - delay, 270))
    time_anchors = [0, 5, 15, 30, 60, 120, 180, 240, 265, 270]
    ratio_anchors = [0.0, 0.06, 0.14, 0.24, 0.38, 0.52, 0.66, 0.78, 0.90, 1.00]
    expected_ratio = float(np.interp(minutes, time_anchors, ratio_anchors))
    return raw / expected_ratio if expected_ratio > 0 else raw


# ==========================================
# 5. 型態檢測函式
# ==========================================
def check_spring(df: pd.DataFrame) -> bool:
    if len(df) < 30:
        return False
    consolidation = df.iloc[-23:-3]
    r_high = consolidation['High'].max()
    r_low = consolidation['Low'].min()
    if (r_high - r_low) / r_low > 0.15:
        return False
    swept = (df.iloc[-2]['Low'] < r_low) or (df.iloc[-3]['Low'] < r_low)
    reclaimed = df.iloc[-1]['Close'] > r_low
    return bool(swept and reclaimed)


def check_fvg(df: pd.DataFrame) -> bool:
    if len(df) < 20:
        return False
    curr_bar = df.iloc[-1]
    for i in range(len(df) - 15, len(df) - 3):
        b1 = df.iloc[i]
        b3 = df.iloc[i + 2]
        if b1['High'] < b3['Low']:
            if curr_bar['Low'] <= b3['Low'] and curr_bar['Close'] >= b1['High']:
                return True
    return False


def check_breakout(df: pd.DataFrame) -> tuple:
    """回傳 (是否突破前 20 個交易日高點, 是否突破前 252 個交易日高點)。"""
    curr_close = float(df.iloc[-1]["Close"])
    is_20d = False
    is_52w = False
    if len(df) >= 21:
        high_20d = float(df["High"].iloc[-21:-1].max())
        is_20d = curr_close >= high_20d
    if len(df) >= 253:
        high_52w = float(df["High"].iloc[-253:-1].max())
        is_52w = curr_close >= high_52w
    return bool(is_20d), bool(is_52w)


# ==========================================
# 5B. CRT / TBS 模組：預設當天跌破 CRT low，當天收復
#     研究報告提案之 body-break 可透過 CRT_TBS_MODE=body 選用。
# ==========================================
CRT_TBS_ENABLED = True
CRT_TBS_VALID_DAYS = int(os.getenv("CRT_TBS_VALID_DAYS", "3"))
CRT_CONFIG = CRTConfig(
    valid_days=CRT_TBS_VALID_DAYS,
    tbs_mode=os.getenv("CRT_TBS_MODE", "wick"),
    require_green_reclaim=os.getenv("CRT_REQUIRE_GREEN", "0") == "1",
)


def check_crt_tbs(df: pd.DataFrame, code: str, name: str,
                  rank: float, est_vol: float) -> list:
    if not CRT_TBS_ENABLED:
        return []
    out = []
    for mode, section in (("single", "crt_single"), ("five", "crt_five")):
        signal = detect_crt_tbs(
            df, mode=mode, confirm_time=SCAN_CONFIRM_MODE,
            config=CRT_CONFIG, estimated_volume=est_vol,
        )
        if signal.get("signal"):
            signal["signal_id"] = f"{code}:{signal['signal_id']}"
            SCAN_DETAILS[(code, section)] = signal
            score = float(signal["score"])
            out.append((section, score, f"• {code} {name}｜評分 {score:.1f}/10"))
    return out


# ==========================================
# 6. 單檔掃描: 先爆量，再判斷低檔與型態
# ==========================================
def scan_stock(code: str, name: str, df: pd.DataFrame,
               tw_now: datetime.datetime, delay: int) -> list:
    """回傳 [(區塊, 排序用爆量倍數, 文字行), ...]"""
    if df is None or len(df) < 61:
        return []
    df = df.sort_index()
    if df.index.has_duplicates:
        df = df[~df.index.duplicated(keep="last")]
    if len(df) < 61:
        return []

    vol5 = float(df["Volume"].iloc[-6:-1].mean())
    est_vol = estimate_volume(df, tw_now, delay)
    prev_vol = float(df["Volume"].iloc[-2])
    vol60 = float(df["Volume"].iloc[-61:-1].mean())
    ratio_1d = est_vol / prev_vol if prev_vol > 0 else 0.0   # 對昨量
    ratio5 = est_vol / vol5 if vol5 > 0 else 0.0             # 對 5 日均量
    ratio60 = est_vol / vol60 if vol60 > 0 else 0.0          # 對 60 日均量
    rank = max(ratio_1d, ratio5, ratio60)                     # 排序用: 三項中最大的倍數
    has_surge = (
        np.isfinite(vol5) and vol5 >= MIN_VOL_5MA
        and np.isfinite(vol60) and vol60 > 0
        and rank >= SURGE_RATIO
    )

    last = df.iloc[-1]
    close, open_ = float(last['Close']), float(last['Open'])
    prev_close = float(df['Close'].iloc[-2])
    day_rng = float(last['High'] - last['Low'])
    strength = (close - float(last['Low'])) / day_rng if day_rng > 0 else 0.5

    pos = None
    if len(df) >= 252:
        year = df.iloc[-252:]
        hi, lo = float(year["High"].max()), float(year["Low"].min())
        pos = (close - lo) / (hi - lo) if hi > lo else 0.5
    ma60 = float(df["Close"].iloc[-60:].mean())

    # LINE 恢復舊版簡潔格式：只顯示代號、名稱、52 週位階與昨量倍數。
    pos_text = f"{pos * 100:.0f}%" if pos is not None else "資料不足"
    info = f"• {code} {name}   [{pos_text} / {ratio_1d:.1f}x]"
    out = []

    # (A) 低檔爆量轉強: 低位階 + 爆量 + 收紅且收在日內上半
    is_up = close > open_ and close > prev_close and strength >= MIN_INTRADAY_STRENGTH
    if has_surge:
        if pos is not None and pos <= LOW_POS_MAX and close <= ma60 * LOW_MA60_TOL and is_up:
            out.append(("low_surge", rank, info))

        # (B) 低檔型態 + 爆量
        if pos is not None and pos <= PATTERN_POS_MAX:
            if check_spring(df):
                out.append(("spring", rank, info))
            if check_fvg(df):
                out.append(("fvg", rank, info))

    # (C) 高檔爆量突破 (僅參考)
    # 強勢創高條件：當日漲幅必須嚴格大於 2%。
    # 漲幅以當日價格相對前一交易日收盤價計算；盤中使用當下有效行情，
    # 盤後則使用正式收盤價，避免把下跌或漲幅不足的股票列入創高區。
    # 強勢創高：以當日收盤價相對前一交易日收盤價計算漲幅，
    # 不使用盤中最高價；收盤未漲超過 2% 就不列入創高。
    daily_close_change = (close / prev_close - 1.0) if prev_close > 0 else float("-inf")
    if has_surge and SHOW_BREAKOUT and daily_close_change > 0.02:
        is_20d, is_52w = check_breakout(df)
        if is_20d or is_52w:
            out.append(("breakout", rank, info))

    # CRT + TBS 不受爆量硬門檻限制；成交量僅輔助評分。
    out.extend(check_crt_tbs(df, code, name, rank, est_vol))

    # Momentum：依長短均線、10日突破、量價強度；不以總本金硬性排除股票。
    momentum = detect_momentum(
        df, confirm_time=SCAN_CONFIRM_MODE, estimated_volume=est_vol
    )
    if momentum.get("signal"):
        momentum["signal_id"] = f"{code}:{momentum['signal_id']}"
        SCAN_DETAILS[(code, "momentum")] = momentum
        score = float(momentum["score"])
        out.append(("momentum", score, f"• {code} {name}｜評分 {score:.1f}/10"))
    return out


def extract_df(data: pd.DataFrame, ticker: str):
    if data is None or data.empty:
        return None
    if isinstance(data.columns, pd.MultiIndex):
        if ticker not in data.columns.get_level_values(0):
            return None
        df = data[ticker]
    else:
        df = data
    df = df[['Open', 'High', 'Low', 'Close', 'Volume']]
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close']).copy()
    if df.empty:
        return None
    df['Volume'] = df['Volume'].fillna(0)
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()          # 統一成「無時區的日期」，方便和即時行情合併
    return df


# ==========================================
# 6.5 歷史 K 線: Yahoo 下載 + 當日快取
# ==========================================
def download_history(tickers: list, period: str = "2y", min_bars: int = 61) -> dict:
    """向 Yahoo 下載指定期間日 K，回傳 {ticker: DataFrame}。
    min_bars: 至少要幾根 K 棒才保留。完整下載用 61；增量更新 (10d/5d) 必須傳 1，
    否則短期資料會被全部丟掉，造成歷史快取永遠不更新。"""
    if not tickers:
        return {}
    try:
        data = yf.download(tickers, period=period, interval="1d", group_by="ticker",
                           progress=False, threads=YF_THREADS, auto_adjust=False)
    except Exception as e:
        print(f"Yahoo 下載失敗: {e}")
        return {}
    out = {}
    for t in tickers:
        df = extract_df(data, t)
        if df is not None and len(df) >= min_bars:
            out[t] = df
    return out


def load_history(tickers: list, tw_now: datetime.datetime) -> dict:
    """跨交易日重用快取；新交易日只更新最近 10 天，只有缺資料/資料不足才下載 2 年。"""
    day = tw_now.strftime("%Y-%m-%d")
    today_ts = pd.Timestamp(day)
    wanted = set(tickers)
    frames, failed = {}, set()
    cache_day = None

    # 不因 cache version 不同就整批丟棄；先驗證資料結構與每檔資料長度。
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, "rb") as f:
                obj = pickle.load(f)
            if not isinstance(obj, dict) or obj.get("version") != CACHE_VERSION:
                print(f"歷史快取版本不符 (快取={obj.get('version', '舊版') if isinstance(obj, dict) else '無效'}，"
                      f"需要={CACHE_VERSION})，丟棄並重新下載")
            elif isinstance(obj.get("frames"), dict):
                cache_day = obj.get("day")
                failed = set(obj.get("failed", []))
                for ticker, df in obj["frames"].items():
                    if ticker not in wanted or not isinstance(df, pd.DataFrame) or df.empty:
                        continue
                    try:
                        clean = extract_df(df, ticker)
                        if clean is None:
                            continue
                        clean = clean[clean.index < today_ts]
                        clean = clean[~clean.index.duplicated(keep="last")].sort_index()
                        if not clean.empty:
                            frames[ticker] = clean
                    except Exception:
                        continue
                print(f"讀取歷史快取: {len(frames)} 檔；快取日期={cache_day or '舊版'}；版本={obj.get('version', '舊版')}")
    except Exception as e:
        print(f"讀取快取失敗 (忽略並重建): {e}")
        frames, failed, cache_day = {}, set(), None

    # 快取跨到新日期時，只下載最近 10 天並合併，避免每次重抓 2 年。
    if frames and cache_day != day:
        refresh_tickers = [t for t in tickers if t in frames]
        print(f"更新 {len(refresh_tickers)} 檔股票最近 10 天資料...")
        recent = download_history(refresh_tickers, period="10d", min_bars=1)
        print(f"最近 10 天資料取得 {len(recent)}/{len(refresh_tickers)} 檔")
        for ticker, fresh_df in recent.items():
            old_df = frames.get(ticker)
            if old_df is None:
                frames[ticker] = fresh_df[fresh_df.index < today_ts]
            else:
                merged = pd.concat([old_df, fresh_df])
                merged = merged[~merged.index.duplicated(keep="last")].sort_index()
                frames[ticker] = merged[merged.index < today_ts]

    # 新股票、舊快取、資料列數不足的股票才下載 2 年完整歷史資料。
    missing = [t for t in tickers if t not in frames or len(frames[t]) < CACHE_MIN_BARS]
    if missing:
        print(f"需完整下載 {len(missing)} 檔歷史 K 線 (threads={YF_THREADS})...")
        full = download_history(missing, period="2y")
        for ticker, fresh_df in full.items():
            clean = fresh_df[fresh_df.index < today_ts]
            old_df = frames.get(ticker)
            if old_df is not None and len(old_df) > len(clean):
                merged = pd.concat([old_df, clean])
                clean = merged[~merged.index.duplicated(keep="last")].sort_index()
                clean = clean[clean.index < today_ts]
            frames[ticker] = clean
        if len(full) >= 0.9 * len(missing):
            failed |= set(missing) - set(full)

    # 每次寫入完整可用資料；不要將當日未完成 K 棒存進歷史快取。
    try:
        with open(CACHE_FILE, "wb") as f:
            pickle.dump({"day": day, "version": CACHE_VERSION,
                         "frames": frames, "failed": sorted(failed)}, f,
                        protocol=pickle.HIGHEST_PROTOCOL)
        print(f"歷史快取已更新: {len(frames)} 檔")
    except Exception as e:
        print(f"寫入快取失敗 (忽略): {e}")

    return {t: df for t, df in frames.items() if t in wanted and len(df) >= 61}


# ==========================================
# 7. 報表
# ==========================================
def build_report(sections: dict, tw_now: datetime.datetime,
                 is_est: bool, early: bool, note: str) -> str:
    title = "盤中預估" if is_est else "盤後收盤"
    if early:
        title += "(開盤初期誤差大)"
    title += note
    lines = [f"📊【{title}】{tw_now.strftime('%Y-%m-%d %H:%M')}", ""]

    blocks = [
        ("low_surge", "🎯 低檔爆量轉強"),
        ("spring", "🔍 低檔破底翻 + 爆量"),
        ("fvg", "🧲 低檔 FVG 回踩 + 爆量"),
    ]
    if CRT_TBS_ENABLED:
        blocks.extend([
            ("crt_single", "🧩 CRT＋TBS：單日長黑"),
            ("crt_five", "🧩 CRT＋TBS：五日合併下跌"),
        ])
    blocks.append(("momentum", "⚡ 動能突破"))
    if SHOW_BREAKOUT:
        blocks.append(("breakout", "🚀 高檔爆量突破 (僅參考)"))

    for key, title_text in blocks:
        items = sorted(sections[key], key=lambda x: x[0], reverse=True)
        total = len(items)
        header = f"{title_text} ({total})" if total <= MAX_PER_SECTION \
            else f"{title_text} (共{total}檔，列前{MAX_PER_SECTION})"
        lines.append(header)
        if items:
            lines.extend(line for _, line in items[:MAX_PER_SECTION])
        else:
            lines.append("無符合標的")
        lines.append("")
    return "\n".join(lines).rstrip()


# ==========================================
# 8. 主程式
# ==========================================
def main():
    global SCAN_CONFIRM_MODE, SNAPSHOT_BUFFER
    SCAN_DETAILS.clear()
    SNAPSHOT_BUFFER = []
    if laoyu_shadow:  # 老余
        laoyu_shadow.reset()
    tw_now = now_tw()

    # 週末直接判斷；平日則先查 TWSE 官方年度休市表。
    # 若確認休市，每天最多成功推播一次，並在下載股票資料前結束。
    closure_reason = get_market_closure_reason(tw_now)
    if closure_reason:
        print(f"台股休市（{tw_now.strftime('%Y-%m-%d %A %H:%M')}）：{closure_reason}；略過掃描。")
        notify_market_closed_once(tw_now, closure_reason)
        return

    universe = fetch_universe()

    # TWSE 仍是必要來源；TPEx 失敗時採方案 B：上市照常掃描。
    if not UNIVERSE_SOURCE_STATUS.get("TWSE", False) or not any(
        suffix == ".TW" for _, suffix in universe.values()
    ):
        msg = (
            f"⚠️【掃描中止】({tw_now.strftime('%Y-%m-%d %H:%M')})\n"
            "上市股票池取得失敗或名單無效；本次不產生選股結果。"
        )
        print(msg)
        send_line_push(msg)
        return
    if UNIVERSE_NOTE:
        print(UNIVERSE_NOTE)

    items = list(universe.items())
    tickers = [f"{code}{info[1]}" for code, info in items]
    sections = {
        "low_surge": [], "spring": [], "fvg": [], "breakout": [],
        "crt_single": [], "crt_five": [], "momentum": [],
    }

    t0 = time.time()
    frames = load_history(tickers, tw_now)
    if not frames:
        msg = "⚠️【掃描中止】歷史 K 線取得失敗；未產生選股結果。"
        print(msg)
        send_line_push(msg)
        return
    print(f"歷史 K 線準備完成 {len(frames)}/{len(tickers)} 檔，耗時 {time.time() - t0:.0f} 秒")

    realtime = fetch_realtime(items)
    today_str = tw_now.strftime("%Y%m%d")
    today_rt = {code: row for code, row in realtime.items() if row.get("date") == today_str}
    is_est, msince = market_mode(tw_now, 0)
    source_note = ""
    fallback_today = {}

    # 不因整體覆蓋率低而中止；只掃描具備有效今日行情的個股，並在報告標示覆蓋率。

    if not today_rt:
        print("MIS 未取得今日日期行情，嘗試刷新 Yahoo 日 K...")
        fresh = download_history(tickers, period="5d", min_bars=1)
        today_ts = pd.Timestamp(tw_now.strftime("%Y-%m-%d"))
        for ticker, fresh_df in fresh.items():
            today_rows = fresh_df[fresh_df.index == today_ts]
            if not today_rows.empty:
                row = today_rows.iloc[-1]
                code = ticker.split(".")[0]
                fallback_today[code] = {
                    "date": today_str,
                    "open": float(row["Open"]), "high": float(row["High"]),
                    "low": float(row["Low"]), "close": float(row["Close"]),
                    "volume": float(row["Volume"]),
                }
            old_rows = fresh_df[fresh_df.index < today_ts]
            if not old_rows.empty:
                base = frames.get(ticker)
                merged = pd.concat([base, old_rows]) if base is not None else old_rows
                merged = merged[~merged.index.duplicated(keep="last")].sort_index()
                frames[ticker] = merged[merged.index < today_ts]
        if fallback_today:
            source_note = "(行情來源：Yahoo 延遲資料)"
        else:
            msg = (
                f"⚠️【掃描中止】({tw_now.strftime('%Y-%m-%d %H:%M')})\n"
                "MIS 未提供今日行情，Yahoo 也未取得今日 K 線。\n"
                "可能是休市日或行情來源異常；不使用前一交易日資料冒充今日結果。"
            )
            print(msg)
            send_line_push(msg)
            return
    else:
        source_note = "(行情來源：證交所 MIS)"

    # 覆蓋率只反映取得有效今日行情的股票數，不作為整次掃描的中止門檻。
    valid_today_count = len(set(today_rt) | set(fallback_today))
    coverage_pct = (valid_today_count / len(items) * 100) if items else 0.0
    coverage_note = f"行情覆蓋 {valid_today_count}/{len(items)} 檔（{coverage_pct:.1f}%）"
    source_note = f"{source_note}｜{coverage_note}" if source_note else coverage_note

    if UNIVERSE_NOTE:
        source_note = f"{source_note}；{UNIVERSE_NOTE}" if source_note else UNIVERSE_NOTE

    today_rows = dict(fallback_today)
    today_rows.update(today_rt)  # MIS 優先
    use_rt = bool(today_rt)
    delay = 0 if use_rt else DATA_DELAY_MIN
    is_est = is_est and bool(today_rows)
    SCAN_CONFIRM_MODE = "intraday" if is_est else "close"
    early = is_est and (msince - delay) < 15

    ok = 0
    skipped_no_today = 0
    stale_count = 0
    STALE_TOL = 0.005   # 歷史昨收與證交所昨收差超過 0.5% 視為歷史資料過期
    for (code, (name, _)), ticker in zip(items, tickers):
        try:
            df = frames.get(ticker)
            if df is None or len(df) < 61:
                continue
            rt = today_rows.get(code)
            if rt is None:
                skipped_no_today += 1
                continue
            df = merge_today(df, rt)
            if df.empty or df.index[-1].date() != tw_now.date():
                skipped_no_today += 1
                continue
            # 歷史昨收必須和證交所昨收一致，否則漲幅、20 日高、均量都會失真，這檔不掃
            mis_prev = rt.get("prev_close")
            if mis_prev and len(df) >= 2:
                hist_prev = float(df["Close"].iloc[-2])
                if abs(hist_prev - mis_prev) / mis_prev > STALE_TOL:
                    stale_count += 1
                    if stale_count <= 10:
                        print(f"{ticker} 歷史昨收 {hist_prev} 與證交所昨收 {mis_prev} 不符，略過")
                    continue
            ok += 1
            main_hits = scan_stock(code, name, df, tw_now, delay)
            for key, ratio, line in main_hits:
                sections[key].append((ratio, line))
                detail = SCAN_DETAILS.get((code, key), {})
                SNAPSHOT_BUFFER.append({
                    "stock_code": code,
                    "stock_name": name,
                    "strategy": detail.get("strategy", key),
                    "section": key,
                    "signal_id": detail.get("signal_id", f"{code}:{key}:{tw_now.date()}"),
                    "close": float(df["Close"].iloc[-1]),
                    "score": detail.get("score"),
                    "sort_metric": float(ratio),
                    "status": SCAN_CONFIRM_MODE,
                    "details": detail,
                    "quote_date": df.index[-1].date().isoformat(),
                    "quote_source": "MIS" if code in today_rt else "Yahoo",
                })
            if laoyu_shadow and laoyu_shadow.enabled():  # 老余：只記錄、不影響上面的選股結果
                try:
                    laoyu_shadow.scan(code, name, df, mode=SCAN_CONFIRM_MODE,
                                      est_volume=estimate_volume(df, tw_now, delay),
                                      extra={"main_spring_hit": any(k == "spring" for k, _, _ in main_hits),
                                             "quote_source": "MIS" if code in today_rt else "Yahoo"})
                except Exception as e:  # noqa: BLE001
                    print(f"[老余破底翻] {code} 略過：{e}")
        except Exception as e:
            print(f"{ticker} 處理失敗: {e}")

    print(
        f"完成掃描 {ok}/{len(tickers)} 檔；缺少今日行情略過 {skipped_no_today} 檔；"
        f"歷史昨收不符略過 {stale_count} 檔；總耗時 {time.time() - t0:.0f} 秒"
    )
    if stale_count:
        stale_note = f"⚠️歷史資料不符略過 {stale_count} 檔"
        source_note = f"{source_note}｜{stale_note}" if source_note else stale_note
    if ok == 0:
        msg = (
            f"⚠️【掃描中止】({tw_now.strftime('%Y-%m-%d %H:%M')})\n"
            "沒有足夠有效的今日行情，未產生選股結果。"
        )
        print(msg)
        send_line_push(msg)
        return

    report = build_report(sections, tw_now, is_est, early, source_note)
    if laoyu_shadow and laoyu_shadow.enabled():  # 老余：兩個區塊附加在報告最後
        try:
            report += "\n\n" + laoyu_shadow.report_block(MAX_PER_SECTION)
        except Exception as e:  # noqa: BLE001
            print(f"[老余破底翻] 區塊失敗（不影響選股）：{e}")
    print(report)
    send_line_push(report)

    # 僅在盤後且上市/上櫃具充分當日行情時保存；盤中同樣推 LINE，但不保存正式歷史。
    # Yahoo 單獨備援無法交叉驗證昨收，正式快照至少需足量的 MIS 今日行情。
    quote_coverage = len(today_rt) / len(items) if items else 0.0
    snap_after = tuple(int(x) for x in os.getenv("SNAPSHOT_AFTER", "13:31").split(":"))
    if (tw_now.hour, tw_now.minute) >= snap_after and SCAN_CONFIRM_MODE == "close":
        saved = save_snapshot(
            trade_date=tw_now.strftime("%Y-%m-%d"),
            run_at=tw_now.isoformat(timespec="seconds"),
            records=SNAPSHOT_BUFFER,
            coverage=min(ok / len(items), quote_coverage) if items else 0.0,
            total_universe=len(items), scanned=ok,
            mode="confirmed", min_coverage=SNAPSHOT_MIN_COVERAGE,
            folder=os.getenv("SNAPSHOT_DIR", "snapshots"),
            keep_days=30, quote_source="MIS",
        )
        if saved:
            print(f"已保存盤後選股快照：{saved}")
        else:
            print(f"本次未更新正式快照：掃描覆蓋率 {ok}/{len(items)}、MIS覆蓋率 {len(today_rt)}/{len(items)}，或已有較新快照")
        # 老余：盤後且覆蓋率達快照門檻時存紀錄；當天第一次才發詳細訊息
        laoyu_cov = min(ok / len(items), quote_coverage) if items else 0.0
        if laoyu_shadow and laoyu_shadow.enabled() and laoyu_cov >= SNAPSHOT_MIN_COVERAGE:
            try:
                print("[老余破底翻]", laoyu_shadow.run_close(tw_now.strftime("%Y-%m-%d"),
                                                           tw_now.isoformat(timespec="seconds"), send_line_push))
            except Exception as e:  # noqa: BLE001
                print(f"[老余破底翻] 盤後紀錄失敗（不影響選股）：{e}")

if __name__ == "__main__":
    main()
    # 大盤策略 B＋I＋底部：獨立模組（index_strategy.py），只在盤後那次推播；出錯不影響選股。拆開時刪除以下幾行即可。
    try:
        import index_strategy
        print("大盤策略：", index_strategy.run_from_scanner(send_line_push, now_tw(), get_market_closure_reason))
    except Exception as e:  # noqa: BLE001
        print(f"大盤策略失敗（不影響選股）：{e}")
