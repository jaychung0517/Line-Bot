import os
import datetime
import requests
import pandas as pd
import yfinance as yf

LINE_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
LINE_USER_ID = os.getenv("LINE_USER_ID")

def send_line_push(message: str):
    if not LINE_ACCESS_TOKEN or not LINE_USER_ID:
        print("LINE 密鑰未設定，略過推播。")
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
    res = requests.post(url, headers=headers, json=payload, timeout=10)
    print("LINE 推播回應碼:", res.status_code)

def fetch_top_stocks() -> dict:
    """從證交所抓取當日成交金額與成交股數前 100 大標的"""
    stock_dict = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    # 1. 成交金額前 100 大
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

    # 2. 成交股數前 100 大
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

    print(f"成功取得熱門股票池，共 {len(stock_dict)} 檔。")
    return stock_dict

def check_spring(df: pd.DataFrame) -> bool:
    """橫向整理破底翻 (Spring) 判定"""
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
    """看漲 FVG / OB 回踩判定"""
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
    """突破高點檢測: 回傳 (is_20d_breakout, is_ath)"""
    if len(df) < 25:
        return False, False
    
    curr_close = df.iloc[-1]['Close']
    
    # 近 20 日高點 (排除今日)
    past_20_bars = df.iloc[-21:-1]
    high_20d = past_20_bars['High'].max()
    is_20d_breakout = curr_close >= high_20d
    
    # 過去 1 年最高點 (排除今日)
    past_year_bars = df.iloc[:-1]
    ath_high = past_year_bars['High'].max()
    is_ath = curr_close >= ath_high
    
    return is_20d_breakout, is_ath

def compute_volume_badge(df: pd.DataFrame) -> str:
    """
    計算成交量倍數標籤:
    1. 相對前一日的增長倍數 (昨比)
    2. 若 5MA 或 60MA 超過 2 倍則額外標記
    """
    curr_vol = df.iloc[-1]['Volume']
    prev_vol = df.iloc[-2]['Volume'] if len(df) >= 2 else curr_vol
    
    # 1. 相對昨日倍數
    ratio_1d = (curr_vol / prev_vol) if prev_vol > 0 else 1.0
    badge = f"[昨比: {ratio_1d:.1f}x]"

    # 2. 相對 5MA 與 60MA 倍數
    vol_5ma = df['Volume'].tail(5).mean()
    vol_60ma = df['Volume'].tail(60).mean() if len(df) >= 60 else df['Volume'].mean()

    ratio_5ma = (curr_vol / vol_5ma) if vol_5ma > 0 else 1.0
    ratio_60ma = (curr_vol / vol_60ma) if vol_60ma > 0 else 1.0

    surge_tags = []
    if ratio_5ma >= 2.0:
        surge_tags.append(f"5MA: {ratio_5ma:.1f}x")
    if ratio_60ma >= 2.0:
        surge_tags.append(f"60MA: {ratio_60ma:.1f}x")

    if surge_tags:
        badge += f" 🔥[{' / '.join(surge_tags)}]"

    return badge

def main():
    stock_dict = fetch_top_stocks()
    if not stock_dict:
        print("未取得股票名單，程序終止。")
        return

    tickers = [f"{code}.TW" for code in stock_dict.keys()]
    
    print("正在批次下載 K 線數據...")
    data = yf.download(tickers, period="1y", interval="1d", group_by="ticker", progress=False)

    breakout_list = []
    spring_list = []
    fvg_list = []

    for code, name in stock_dict.items():
        ticker = f"{code}.TW"
        try:
            if ticker not in data or data[ticker].empty:
                continue
            
            df = data[ticker].dropna()
            if len(df) < 30:
                continue

            # 基本流動性門檻：近 5 日日均量大於 1,000 張
            vol_5ma = df['Volume'].tail(5).mean()
            if vol_5ma < 1_000_000:
                continue

            # 產生量能標籤
            vol_badge = compute_volume_badge(df)
            stock_label = f"• {code} {name} {vol_badge}"
            
            # 1. 突破判定 (創歷史新高 / 突破 20 日高)
            is_20d, is_ath = check_breakout(df)
            if is_ath:
                breakout_list.append(f"{stock_label} (創歷史/波段新高)")
            elif is_20d:
                breakout_list.append(f"{stock_label} (突破20日高)")

            # 2. 結構型態判定
            if check_spring(df):
                spring_list.append(stock_label)
            elif check_fvg(df):
                fvg_list.append(stock_label)
        except Exception as e:
            continue

    # 格式化個股名單為換行排列
    breakout_text = "\n".join(breakout_list) if breakout_list else "無符合標的"
    spring_text = "\n".join(spring_list) if spring_list else "無符合標的"
    fvg_text = "\n".join(fvg_list) if fvg_list else "無符合標的"

    today_str = datetime.date.today().strftime("%Y-%m-%d")
    report = f"📊【明日早盤觀察名單】({today_str})\n\n"
    report += f"🚀 突破20日高 / 創新高:\n{breakout_text}\n\n"
    report += f"🔍 橫向整理破底翻:\n{spring_text}\n\n"
    report += f"🎯 多頭 FVG/OB 回踩:\n{fvg_text}"

    print(report)
    send_line_push(report)

if __name__ == "__main__":
    main()
