import os
import re
import json
import requests
import pandas as pd
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    PushMessageRequest,
    TextMessage
)

HISTORY_FILE = "previous_ranks.json"

# -------------------------------------------------------------
# 1. 讀取與儲存歷史名次 (JSON)
# -------------------------------------------------------------
def load_previous_ranks() -> dict:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"讀取歷史紀錄異常: {e}")
    return {}

def save_current_ranks(current_ranks: dict):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(current_ranks, f, ensure_ascii=False, indent=2)
        print("今日名次已成功存檔。")
    except Exception as e:
        print(f"存檔異常: {e}")


# -------------------------------------------------------------
# 2. 取得 0050 成分股：優先連線期交所官方端點 (不擋海外 IP)
# -------------------------------------------------------------
def fetch_0050_components() -> tuple[set, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    # 管道 1：期貨交易所「臺灣50指數成分股比重」官方頁面 (每日更新、不擋海外 IP)
    taifex_url = "https://www.taifex.com.tw/cht/2/weightedPropertion"
    try:
        res = requests.get(taifex_url, headers=headers, timeout=12)
        if res.status_code == 200:
            matches = re.findall(r"<td>(\d{4})</td>", res.text)
            if matches:
                # 取得前 50 檔成分股代號
                stocks = set(matches[:50])
                if len(stocks) >= 48:
                    print(f"成功自期交所官方端點同步 0050 成分股 (共 {len(stocks)} 檔)")
                    return stocks, f"官方即時同步 ({len(stocks)}檔)"
    except Exception as e:
        print(f"期交所端點連線略過: {e}")

    # 管道 2：備援名單 (已補齊 2383台光電、3017奇鋐、3037欣興 等全部50檔)
    fallback_50 = {
        "1101", "1216", "1301", "1303", "1326", "1590", "2002", "2207", "2303", "2308",
        "2317", "2327", "2330", "2345", "2357", "2379", "2382", "2383", "2395", "2408",
        "2412", "2454", "2603", "2609", "2615", "2801", "2880", "2881", "2882", "2883",
        "2884", "2885", "2886", "2887", "2890", "2891", "2892", "2912", "3008", "3017",
        "3034", "3037", "3045", "3231", "3661", "3711", "4904", "4938", "5871", "5880"
    }
    print("外部接口連線受限，採用最新靜態備援名單。")
    return fallback_50, "靜態備援名單"


# -------------------------------------------------------------
# 3. 取得全上市股票真實收盤價與總市值 (TWSE OpenAPI)
# -------------------------------------------------------------
def fetch_twse_real_market_cap() -> pd.DataFrame:
    headers = {"User-Agent": "Mozilla/5.0"}
    
    # 步驟 A: 抓取全上市公司實收資本額換算發行股數
    company_url = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
    shares_map = {}
    try:
        c_res = requests.get(company_url, headers=headers, timeout=15)
        if c_res.status_code == 200:
            for item in c_res.json():
                code = str(item.get("公司代號", "")).strip()
                cap_str = str(item.get("實收資本額", "0")).replace(",", "").strip()
                try:
                    capital = float(cap_str)
                    shares_map[code] = capital / 10.0  # 面額10元換算發行股數
                except ValueError:
                    continue
    except Exception as e:
        print(f"上市公司股本資料讀取失敗: {e}")

    if not shares_map:
        print("無法取得股本資料，終止分析。")
        return pd.DataFrame()

    # 步驟 B: 抓取全上市收盤行情
    price_url = "
