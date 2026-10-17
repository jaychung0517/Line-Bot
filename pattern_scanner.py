import os
import time
import pickle
import datetime
import requests
import numpy as np
import pandas as pd
import yfinance as yf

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


def send_line_push(message: str):
    if not LINE_ACCESS_TOKEN or not LINE_USER_ID:
        print("[警告] LINE 密鑰未設定，略過推播。請檢查 GitHub Secrets！")
        return
    url = "https://api.line.me/v2/bot/message/push"
    headers = {
        "Authorization": f"Bearer {LINE_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    for part in split_message(message):
        payload = {"to": LINE_USER_ID, "messages": [{"type": "text", "text": part}]}
        try:
            res = requests.post(url, headers=headers, json=payload, timeout=15)
            print("LINE 推播回應碼:", res.status_code)
            if res.status_code != 200:
                print("LINE 錯誤訊息:", res.text)
        except Exception as e:
            print(f"LINE 推播發送失敗: {e}")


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


def fetch_universe() -> dict:
    """回傳 {代號: (名稱, yahoo 後綴)}，用前一交易日成交量預篩流動性。"""
    universe = {}
    sources = [
        ("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", ".TW",
         ("Code", "證券代號"), ("Name", "證券名稱"), ("TradeVolume", "成交股數")),
        ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", ".TWO",
         ("SecuritiesCompanyCode", "Code"), ("CompanyName", "Name"),
         ("TradingShares", "TradeVolume")),
    ]
    for url, suffix, ck, nk, vk in sources:
        count = 0
        try:
            res = requests.get(url, headers=HEADERS, timeout=20)
            rows = res.json()
            if not isinstance(rows, list):
                raise ValueError("回傳格式非預期")
            for r in rows:
                code = str(_pick(r, *ck) or "").strip()
                if not _valid_code(code):
                    continue
                name = str(_pick(r, *nk) or code).strip()
                v = _pick(r, *vk)
                if v is not None and _to_float(v) < MIN_PREV_VOL:
                    continue
                universe[code] = (name, suffix)
                count += 1
        except Exception as e:
            print(f"取得股票池失敗 ({url}): {e}")
        print(f"{suffix} 股票池: {count} 檔")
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
    close = _num(r.get("z"))                       # 最新成交價
    if close is None:                              # 尚無成交價: 退而用買賣一檔中間價
        bid, ask = _first_price(r.get("b")), _first_price(r.get("a"))
        if bid and ask:
            close = (bid + ask) / 2
    lots = _num(r.get("v"))                        # 累計成交量，單位: 張
    date = str(r.get("d") or "").strip()           # 資料日期 YYYYMMDD
    if None in (o, h, l, close, lots) or len(date) != 8:
        return None
    return {"date": date, "open": o, "high": h, "low": l,
            "close": close, "volume": lots * 1000}  # 轉成股，和 Yahoo 單位一致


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
    """回傳 (是否盤中預估模式, 開盤後經過分鐘)。"""
    if tw_now.weekday() >= 5:
        return False, 0
    msince = (tw_now.hour - 9) * 60 + tw_now.minute
    return (0 <= msince <= 270 + delay), msince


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
    """回傳 (是否突破 20 日高, 是否創 52 週高)。"""
    if len(df) < 25:
        return False, False
    curr_close = df.iloc[-1]['Close']
    high_20d = df.iloc[-21:-1]['High'].max()
    high_52w = df.iloc[:-1]['High'].max()
    return bool(curr_close >= high_20d), bool(curr_close >= high_52w)


# ==========================================
# 6. 單檔掃描: 先爆量，再判斷低檔與型態
# ==========================================
def scan_stock(code: str, name: str, df: pd.DataFrame,
               tw_now: datetime.datetime, delay: int) -> list:
    """回傳 [(區塊, 排序用爆量倍數, 文字行), ...]"""
    vol5 = float(df['Volume'].iloc[-6:-1].mean())
    if vol5 < MIN_VOL_5MA:
        return []

    est_vol = estimate_volume(df, tw_now, delay)
    prev_vol = float(df['Volume'].iloc[-2])
    vol60 = float(df['Volume'].iloc[-61:-1].mean())
    ratio_1d = est_vol / prev_vol if prev_vol > 0 else 0.0   # 對昨量
    ratio5 = est_vol / vol5                                   # 對 5 日均量
    ratio60 = est_vol / vol60 if vol60 > 0 else 0.0           # 對 60 日均量
    rank = max(ratio_1d, ratio5, ratio60)                     # 排序用: 三項中最大的倍數
    if rank < SURGE_RATIO:            # 三項都沒到門檻 = 沒爆量，直接排除
        return []

    last = df.iloc[-1]
    close, open_ = float(last['Close']), float(last['Open'])
    prev_close = float(df['Close'].iloc[-2])
    day_rng = float(last['High'] - last['Low'])
    strength = (close - float(last['Low'])) / day_rng if day_rng > 0 else 0.5

    hi, lo = float(df['High'].max()), float(df['Low'].min())
    pos = (close - lo) / (hi - lo) if hi > lo else 0.5      # 52 週區間位階
    ma60 = float(df['Close'].iloc[-60:].mean())

    info = f"• {code} {name}   [{pos * 100:.0f}% / {ratio_1d:.1f}x]"
    out = []

    # (A) 低檔爆量轉強: 低位階 + 爆量 + 收紅且收在日內上半
    is_up = close > open_ and close > prev_close and strength >= MIN_INTRADAY_STRENGTH
    if pos <= LOW_POS_MAX and close <= ma60 * LOW_MA60_TOL and is_up:
        out.append(("low_surge", rank, info))

    # (B) 低檔型態 + 爆量
    if pos <= PATTERN_POS_MAX:
        if check_spring(df):
            out.append(("spring", rank, info))
        elif check_fvg(df):
            out.append(("fvg", rank, info))

    # (C) 高檔爆量突破 (僅參考)
    if SHOW_BREAKOUT:
        is_20d, is_52w = check_breakout(df)
        if is_52w or is_20d:
            out.append(("breakout", rank, info))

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
def download_history(tickers: list) -> dict:
    """向 Yahoo 下載 1 年日 K，回傳 {ticker: DataFrame}。"""
    try:
        data = yf.download(tickers, period="1y", interval="1d", group_by="ticker",
                           progress=False, threads=YF_THREADS, auto_adjust=False)
    except Exception as e:
        print(f"Yahoo 下載失敗: {e}")
        return {}
    out = {}
    for t in tickers:
        df = extract_df(data, t)
        if df is not None and len(df) >= 60:
            out[t] = df
    return out


def load_history(tickers: list, tw_now: datetime.datetime) -> dict:
    """歷史日 K 一天內不會變，所以當天只下載一次；快取只存「今天以前」的 K 棒。"""
    day = tw_now.strftime("%Y-%m-%d")
    frames, failed = {}, set()
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, "rb") as f:
                obj = pickle.load(f)
            if obj.get("day") == day:
                frames, failed = obj["frames"], set(obj.get("failed", []))
                print(f"讀取當日歷史快取: {len(frames)} 檔")
    except Exception as e:
        print(f"讀取快取失敗 (忽略): {e}")

    missing = [t for t in tickers if t not in frames and t not in failed]
    if missing:
        print(f"需向 Yahoo 下載 {len(missing)} 檔 (threads={YF_THREADS})...")
        new = download_history(missing)
        today_ts = pd.Timestamp(day)
        for t, df in new.items():
            frames[t] = df[df.index < today_ts]
        # 只有絕大多數都成功時，才把沒資料的記成「放棄」，避免被限流時整批被跳過
        if len(new) >= 0.9 * len(missing):
            failed |= set(missing) - set(new)
        try:
            with open(CACHE_FILE, "wb") as f:
                pickle.dump({"day": day, "frames": frames, "failed": sorted(failed)}, f)
        except Exception as e:
            print(f"寫入快取失敗 (忽略): {e}")
    return {t: df for t, df in frames.items() if t in set(tickers)}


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
    universe = fetch_universe() or fetch_top_stocks_fallback()
    if not universe:
        msg = (f"⚠️【提醒】({now_tw().strftime('%Y-%m-%d %H:%M')})\n"
               "無法取得股票池（可能是連線受限或 API 欄位變動）。")
        print(msg)
        send_line_push(msg)
        return

    items = list(universe.items())
    tickers = [f"{code}{info[1]}" for code, info in items]
    sections = {"low_surge": [], "spring": [], "fvg": [], "breakout": []}

    # (1) 歷史日 K: 優先讀當日快取，沒有才向 Yahoo 下載
    t0 = time.time()
    frames = load_history(tickers, now_tw())
    if not frames:
        msg = "⚠️【提醒】歷史 K 線取得失敗。"
        print(msg)
        send_line_push(msg)
        return
    print(f"歷史 K 線準備完成 {len(frames)}/{len(tickers)} 檔，耗時 {time.time() - t0:.0f} 秒")

    # (2) 證交所即時行情: 放在最後抓，數字最新
    realtime = fetch_realtime(items)
    use_rt = bool(realtime)
    tw_now = now_tw()
    market_started = tw_now.weekday() < 5 and (tw_now.hour * 60 + tw_now.minute) >= 9 * 60
    if not use_rt and market_started:
        # 開盤後卻拿不到即時行情: 改用 Yahoo (含今日、有延遲) 重新下載，不用快取
        print("即時行情失敗，改用 Yahoo 延遲資料重新下載...")
        frames = download_history(tickers) or frames
    base_delay = 0 if use_rt else DATA_DELAY_MIN
    # 開盤前/休市時即時行情本來就沒有今日成交資料，不算失敗；開盤後才提示
    note = "(即時行情失敗，改用Yahoo延遲資料)" if (market_started and not use_rt) else ""

    is_est, msince = market_mode(tw_now, base_delay)
    if use_rt:   # 平日但國定假日休市時，即時行情的日期不會是今天
        today_str = tw_now.strftime("%Y%m%d")
        is_est = is_est and any(v["date"] == today_str for v in realtime.values())
    early = is_est and (msince - base_delay) < 15

    ok = 0
    for (code, (name, _)), ticker in zip(items, tickers):
        try:
            df = frames.get(ticker)
            if df is None:
                continue
            rt = realtime.get(code)
            if rt:
                df = merge_today(df, rt)
                delay = 0
            else:
                delay = DATA_DELAY_MIN
            # 盤中卻沒有今天的 K 棒 (停牌/尚未成交) -> 略過，避免拿昨天資料充數
            if is_est and df.index[-1].date() != tw_now.date():
                continue
            ok += 1
            for key, ratio, line in scan_stock(code, name, df, tw_now, delay):
                sections[key].append((ratio, line))
        except Exception as e:
            print(f"{ticker} 處理失敗: {e}")
    print(f"完成掃描 {ok}/{len(tickers)} 檔，總耗時 {time.time() - t0:.0f} 秒")

    report = build_report(sections, tw_now, is_est, early, note)
    print(report)
    send_line_push(report)


if __name__ == "__main__":
    main()
