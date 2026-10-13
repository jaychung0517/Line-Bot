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
    try:
        res = requests.post(url, headers=headers, json=payload, timeout=10)
        print("LINE 推播回應碼:", res.status_code)
    except Exception as e:
        print(f"LINE 推播發送失敗: {e}")

# ==========================================
# 2. 爬取熱門股池 (證交所成交金額與成交量排行)
# ==========================================
def fetch_top_stocks() -> dict:
    """
    從證交所抓取：
    1. 當日成交金額 (成交值) 前 100 大
    2. 當日成交股數 (成交量) 前 100 大
    回傳: { '2330': '台積電', '2603': '長榮', ... }
    """
    stock_dict = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    # 1. 成交金額排行 (主流族群、高價權值股)
    url_val = "https://www.twse.com.tw/rwd/zh/afterTrading/A112?response=json"
    try:
        res = requests.get(url_val, headers=headers, timeout=10)
        data = res.json()
        if "data" in data:
            for row in data["data"]:
                code = str(row[1]).strip()
                name = str(row[2]).strip()
                # 只保留 4 碼純普通股，排除權證與 00 開頭 ETF
                if len(code) == 4 and code.isdigit() and not code.startswith("00"):
                    stock_dict[code] = name
    except Exception as e:
        print(f"抓取成交金額排行失敗: {e}")

    # 2. 成交股數排行 (高人氣、高週轉個
