import os
import datetime
import requests
import numpy as np
import pandas as pd
import yfinance as yf

# ==========================================
# 1. 環境變數與 LINE 推播設定
# ==========================================
LINE_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
LINE_USER_ID = os.getenv("LINE_USER_ID")

def send_line_push(message: str):
    """發送 LINE Push Message"""
    if not LINE_ACCESS_TOKEN or not LINE_USER_ID:
        print("[警告] LINE 密鑰未設定，略過推播。請檢查 GitHub Secrets！")
        return
    url = "https://api.line.me/v2/bot/message/push"
    headers = {
        "Authorization": f"Bearer {LINE_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    payload = {
        "to": LINE_USER_ID,
        "messages": [{"type": "text", "text": message}]
    }
    try:
        res = requests.post(url, headers=headers, json=payload, timeout=15)
        print("LINE 推播回應碼:", res.status_code)
        if res.status_code != 200:
            print("LINE 錯誤訊息:", res.text)
    except Exception as e:
        print(f"LINE 推播發送失敗: {e}")

# ==========================================
# 2. 爬取熱門股池 (僅從證交所成交金額與成交量排行抓取)
# ==========================================
def fetch_top_stocks() -> dict:
    stock_dict = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    # 1. 抓取成交金額排行
    url_val = "https://www.twse.com.tw/rwd/zh/afterTrading/A112?response=json"
    try:
        res = requests.get(url_val, headers=headers, timeout=10)
        data = res.json()
        if "data" in data:
            for row in data["data"]:
                code = str(row[1]).strip()
                name = str(row[2]).strip()
                if len(code) == 4 and code.isdigit() and not code.startswith("00"):
                    stock_dict[code] = name
    except Exception as e:
        print(f"抓取成交金額排行失敗: {e}")

    # 2. 抓取成交股數排行
    url_vol = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX20?response=json"
    try:
        res = requests.get(url_vol, headers=headers, timeout=10)
        data = res.json()
        if "data" in data:
            for row in data["data"]:
                code = str(row[1]).strip()
                name = str(row[2]).strip()
                if len(code) == 4 and code.isdigit() and not code.startswith("00"):
                    stock_dict[code] = name
    except Exception as e:
        print(f"抓取成交股數排行失敗: {e}")

    print(f"從證交所成功取得股票池，共 {len(stock_dict)} 檔。")
    return stock_dict

# ==========================================
# 3. 台股 U 型累積曲線預估量演算法
# ==========================================
def get_current_volume_and_mode(df: pd.DataFrame) -> tuple[float, bool]:
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    tw_now = utc_now + datetime.timedelta(hours=8)
    curr_raw_vol = float(df.iloc[-1]['Volume'])
    
    is_trading_hour = (tw_now.hour == 9 and tw_now.minute >= 0) or \
                      (10 <= tw_now.hour <= 12) or \
                      (tw_now.hour == 13 and tw_now.minute < 30)

    if is_trading_hour:
        minutes_passed = (tw_now.hour - 9) * 60 + tw_now.minute
        minutes_passed = max(5, min(minutes_passed, 270))

        time_anchors = [0,   5,    15,   30,   60,   120,  180,  240,  265,  270]
        ratio_anchors = [0.0, 0.06, 0.14, 0.24, 0.38, 0.52, 0.66, 0.78, 0.90, 1.00]

        expected_ratio = float(np.interp(minutes_passed, time_anchors, ratio_anchors))
        est_vol = curr_raw_vol / expected_ratio if expected_ratio > 0 else curr_raw_vol
        return est_vol, True
    else:
        return curr_raw_vol, False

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
    return swept and reclaimed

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

def check_breakout(df: pd.DataFrame) -> tuple[bool, bool]:
    if len(df) < 25:
        return False, False
    curr_close = df.iloc[-1]['Close']
    past_20_bars = df.iloc[-21:-1]
    high_20d = past_20_bars['High'].max()
    is_20d_breakout = curr_close >= high_20d
    
    past_year_bars = df.iloc[:-1]
    ath_high = past_year_bars['High'].max()
    is_ath = curr_close >= ath_high
    
    return is_20d_breakout, is_ath

# ==========================================
# 5. 精簡化量能文字標籤
# ==========================================
def compute_volume_badge(df: pd.DataFrame, target_vol: float) -> str:
    prev_vol = float(df.iloc[-2]['Volume']) if len(df) >= 2 else target_vol
    ratio_1d = (target_vol / prev_vol) if prev_vol > 0 else 1.0
    badge = f"[{ratio_1d:.1f}x]"

    vol_5ma = df['Volume'].iloc[-6:-1].mean() if len(df) >= 6 else df['Volume'].mean()
    vol_60ma = df['Volume'].iloc[-61:-1].mean() if len(df) >= 61 else df['Volume'].mean()

    ratio_5ma = (target_vol / vol_5ma) if vol_5ma > 0 else 1.0
    ratio_60ma = (target_vol / vol_60ma) if vol_60ma > 0 else 1.0

    surge_tags = []
    if ratio_5ma >= 2.0:
        surge_tags.append(f"5M:{ratio_5ma:.1f}x")
    if ratio_60ma >= 2.0:
        surge_tags.append(f"60M:{ratio_60ma:.1f}x")

    if surge_tags:
        badge += f" 🔥{'/'.join(surge_tags)}"

    return badge

# ==========================================
# 6. 主執行程式
# ==========================================
def main():
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    tw_now = utc_now + datetime.timedelta(hours=8)
    
    stock_dict = fetch_top_stocks()
    if not stock_dict:
        msg = f"⚠️【提醒】({tw_now.strftime('%Y-%m-%d %H:%M')})\n無法從證交所取得排行名單（可能非交易日或連線受限）。"
        print(msg)
        send_line_push(msg)
        return

    tickers = [f"{code}.TW" for code in stock_dict.keys()]
    
    print(f"正在批次下載 {len(tickers)} 檔 K 線數據...")
    data = yf.download(tickers, period="1y", interval="1d", group_by="ticker", progress=False)

    breakout_list = []
    spring_list = []
    fvg_list = []
    is_est_mode = False

    for code, name in stock_dict.items():
        ticker = f"{code}.TW"
        try:
            if ticker not in data or data[ticker].empty:
                continue
            
            df = data[ticker].dropna()
            if len(df) < 30:
                continue

            eval_vol, is_est_mode = get_current_volume_and_mode(df)

            vol_5ma_hist = df['Volume'].iloc[-6:-1].mean()
            if vol_5ma_hist < 1_000_000:
                continue

            vol_badge = compute_volume_badge(df, eval_vol)
            
            # 1. 突破判定
            is_20d, is_ath = check_breakout(df)
            if is_ath:
                breakout_list.append(f"• {code} {name} {vol_badge} [創高]")
            elif is_20d:
                breakout_list.append(f"• {code} {name} {vol_badge} [破20]")

            # 2. 結構型態判定
            if check_spring(df):
                spring_list.append(f"• {code} {name} {vol_badge}")
            elif check_fvg(df):
                fvg_list.append(f"• {code} {name} {vol_badge}")
        except Exception as e:
            continue

    breakout_text = "\n".join(breakout_list) if breakout_list else "無符合標的"
    spring_text = "\n".join(spring_list) if spring_list else "無符合標的"
    fvg_text = "\n".join(fvg_list) if fvg_list else "無符合標的"

    time_header = "盤中預估" if is_est_mode else "盤後收盤"
    
    report = f"📊【{time_header}觀察名單】({tw_now.strftime('%Y-%m-%d %H:%M')})\n\n"
    report += f"🚀 突破/創新高:\n{breakout_text}\n\n"
    report += f"🔍 橫向整理破底翻:\n{spring_text}\n\n"
    report += f"🎯 多頭 FVG/OB 回踩:\n{fvg_text}"

    print(report)
    send_line_push(report)

if __name__ == "__main__":
    main()
