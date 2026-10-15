import os
import time
import datetime
import requests
import numpy as np
import pandas as pd
import yfinance as yf

# ==========================================
# 0. 參數區 (想調整門檻改這裡就好)
# ==========================================
DATA_DELAY_MIN = 20          # Yahoo 台股報價延遲分鐘數 (依實際情況調整)
MIN_PREV_VOL = 200_000       # 股票池預篩: 前一交易日成交量下限 (股)
MIN_VOL_5MA = 1_000_000      # 5 日均量下限 (股) = 1000 張
SURGE_RATIO = 2.0            # 爆量定義: 預估量 >= 5 日均量 x 倍數
LOW_POS_MAX = 0.35           # 低檔定義: 52 週區間位階 <= 35% (0=最低, 1=最高)
LOW_MA60_TOL = 1.05          # 低檔定義: 收盤 <= 60MA x 1.05
PATTERN_POS_MAX = 0.5        # 破底翻 / FVG 要求的位階上限
MIN_INTRADAY_STRENGTH = 0.5  # 收盤需在當日 (高-低) 區間的上半部
MAX_PER_SECTION = 15         # 每個區塊最多列出幾檔
SHOW_BREAKOUT = True         # 是否另外列出「高檔爆量突破」(僅參考)
CHUNK_SIZE = 100             # yfinance 每批下載檔數

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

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
# 3. 盤中預估量 (含 Yahoo 延遲補償)
# ==========================================
def market_mode(tw_now: datetime.datetime) -> tuple:
    """回傳 (是否盤中預估模式, 開盤後經過分鐘)。"""
    if tw_now.weekday() >= 5:
        return False, 0
    msince = (tw_now.hour - 9) * 60 + tw_now.minute
    return (0 <= msince <= 270 + DATA_DELAY_MIN), msince


def estimate_volume(df: pd.DataFrame, tw_now: datetime.datetime) -> float:
    raw = float(df['Volume'].iloc[-1])
    is_est, msince = market_mode(tw_now)
    # 最後一根必須是「今天」的 K 棒才做預估 (避免假日/未開盤誤判)
    if not is_est or df.index[-1].date() != tw_now.date():
        return raw

    minutes = max(10, min(msince - DATA_DELAY_MIN, 270))
    time_anchors = [0, 5, 15, 30, 60, 120, 180, 240, 265, 270]
    ratio_anchors = [0.0, 0.06, 0.14, 0.24, 0.38, 0.52, 0.66, 0.78, 0.90, 1.00]
    expected_ratio = float(np.interp(minutes, time_anchors, ratio_anchors))
    return raw / expected_ratio if expected_ratio > 0 else raw


# ==========================================
# 4. 型態檢測函式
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
# 5. 量能標籤
# ==========================================
def compute_volume_badge(df: pd.DataFrame, target_vol: float) -> str:
    prev_vol = float(df.iloc[-2]['Volume']) if len(df) >= 2 else target_vol
    ratio_1d = (target_vol / prev_vol) if prev_vol > 0 else 1.0
    badge = f"[{ratio_1d:.1f}x]"

    vol_5ma = df['Volume'].iloc[-6:-1].mean()
    vol_60ma = df['Volume'].iloc[-61:-1].mean() if len(df) >= 61 else df['Volume'].mean()
    ratio_5ma = (target_vol / vol_5ma) if vol_5ma > 0 else 1.0
    ratio_60ma = (target_vol / vol_60ma) if vol_60ma > 0 else 1.0

    tags = [f"5M:{ratio_5ma:.1f}x"]
    if ratio_60ma >= 2.0:
        tags.append(f"60M:{ratio_60ma:.1f}x")
    return badge + " 🔥" + "/".join(tags)


# ==========================================
# 6. 單檔掃描: 先爆量，再判斷低檔與型態
# ==========================================
def scan_stock(code: str, name: str, df: pd.DataFrame, tw_now: datetime.datetime) -> list:
    """回傳 [(區塊, 排序用爆量倍數, 文字行), ...]"""
    vol5 = float(df['Volume'].iloc[-6:-1].mean())
    if vol5 < MIN_VOL_5MA:
        return []

    est_vol = estimate_volume(df, tw_now)
    ratio5 = est_vol / vol5
    if ratio5 < SURGE_RATIO:          # 沒爆量直接排除
        return []

    last = df.iloc[-1]
    close, open_ = float(last['Close']), float(last['Open'])
    prev_close = float(df['Close'].iloc[-2])
    day_rng = float(last['High'] - last['Low'])
    strength = (close - float(last['Low'])) / day_rng if day_rng > 0 else 0.5

    hi, lo = float(df['High'].max()), float(df['Low'].min())
    pos = (close - lo) / (hi - lo) if hi > lo else 0.5      # 52 週區間位階
    ma60 = float(df['Close'].iloc[-60:].mean())

    badge = compute_volume_badge(df, est_vol)
    info = f"• {code} {name} {close:.2f} 位階{pos * 100:.0f}% {badge}"
    out = []

    # (A) 低檔爆量轉強: 低位階 + 爆量 + 收紅且收在日內上半
    is_up = close > open_ and close > prev_close and strength >= MIN_INTRADAY_STRENGTH
    if pos <= LOW_POS_MAX and close <= ma60 * LOW_MA60_TOL and is_up:
        out.append(("low_surge", ratio5, info))

    # (B) 低檔型態 + 爆量
    if pos <= PATTERN_POS_MAX:
        if check_spring(df):
            out.append(("spring", ratio5, info))
        elif check_fvg(df):
            out.append(("fvg", ratio5, info))

    # (C) 高檔爆量突破 (僅參考)
    if SHOW_BREAKOUT:
        is_20d, is_52w = check_breakout(df)
        if is_52w:
            out.append(("breakout", ratio5, info + " [52週高]"))
        elif is_20d:
            out.append(("breakout", ratio5, info + " [破20]"))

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
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close']).copy()
    if df.empty:
        return None
    df['Volume'] = df['Volume'].fillna(0)
    return df


# ==========================================
# 7. 報表
# ==========================================
def build_report(sections: dict, tw_now: datetime.datetime) -> str:
    is_est, msince = market_mode(tw_now)
    title = "盤中預估" if is_est else "盤後收盤"

    lines = [f"📊【{title}・低檔爆量觀察】({tw_now.strftime('%Y-%m-%d %H:%M')})"]
    if is_est and (msince - DATA_DELAY_MIN) < 15:
        lines.append("⚠️ 開盤初期，預估量誤差大，僅供參考")
    lines.append(f"條件: 量≥5日均量x{SURGE_RATIO:g}｜低檔=52週位階≤{LOW_POS_MAX * 100:.0f}%")
    lines.append("")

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
    tw_now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)

    universe = fetch_universe() or fetch_top_stocks_fallback()
    if not universe:
        msg = (f"⚠️【提醒】({tw_now.strftime('%Y-%m-%d %H:%M')})\n"
               "無法取得股票池（可能是連線受限或 API 欄位變動）。")
        print(msg)
        send_line_push(msg)
        return

    items = list(universe.items())
    print(f"共 {len(items)} 檔，分批下載 K 線...")
    sections = {"low_surge": [], "spring": [], "fvg": [], "breakout": []}

    for i in range(0, len(items), CHUNK_SIZE):
        chunk = items[i:i + CHUNK_SIZE]
        tickers = [f"{code}{info[1]}" for code, info in chunk]
        try:
            data = yf.download(tickers, period="1y", interval="1d", group_by="ticker",
                               progress=False, threads=True, auto_adjust=False)
        except Exception as e:
            print(f"第 {i // CHUNK_SIZE + 1} 批下載失敗: {e}")
            continue

        for (code, (name, _)), ticker in zip(chunk, tickers):
            try:
                df = extract_df(data, ticker)
                if df is None or len(df) < 60:
                    continue
                for key, ratio, line in scan_stock(code, name, df, tw_now):
                    sections[key].append((ratio, line))
            except Exception as e:
                print(f"{ticker} 處理失敗: {e}")
        time.sleep(1)

    report = build_report(sections, tw_now)
    print(report)
    send_line_push(report)


if __name__ == "__main__":
    main()
