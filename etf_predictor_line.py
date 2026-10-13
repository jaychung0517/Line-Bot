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
# 1. 0050 最新完整 50 檔官方成分股代碼 (手動維護清單)
# -------------------------------------------------------------
CURRENT_0050 = {
    "2330",  # 台積電
    "2454",  # 聯發科
    "2308",  # 台達電
    "2317",  # 鴻海
    "3711",  # 日月光投控
    "2303",  # 聯電
    "2383",  # 台光電
    "1303",  # 南亞
    "3037",  # 欣興
    "2881",  # 富邦金
    "2891",  # 中信金
    "2882",  # 國泰金
    "3017",  # 奇鋐
    "2345",  # 智邦
    "2887",  # 台新新光金
    "2327",  # 國巨*
    "2382",  # 廣達
    "2360",  # 致茂
    "2885",  # 元大金
    "2884",  # 玉山金
    "3008",  # 大立光
    "6669",  # 緯穎
    "2357",  # 華碩
    "3443",  # 創意
    "2408",  # 南亞科
    "2883",  # 凱基金
    "3653",  # 健策
    "2886",  # 兆豐金
    "2890",  # 永豐金
    "2412",  # 中華電
    "3231",  # 緯創
    "2059",  # 川湖
    "2301",  # 光寶科
    "2344",  # 華邦電
    "2880",  # 華南金
    "2892",  # 第一金
    "4958",  # 臻鼎-KY
    "2368",  # 金像電
    "3665",  # 貿聯-KY
    "1216",  # 統一
    "6446",  # 藥華藥
    "8046",  # 南電
    "2449",  # 京元電子
    "7769",  # 鴻勁
    "2395",  # 研華
    "2603",  # 長榮
    "5880",  # 合庫金
    "4904",  # 遠傳
    "3045",  # 台灣大
    "6505",  # 台塑化
}


# -------------------------------------------------------------
# 2. 讀取與儲存歷史名次 (JSON)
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
    if not current_ranks:
        return
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(current_ranks, f, ensure_ascii=False, indent=2)
        print("今日名次已成功存檔。")
    except Exception as e:
        print(f"存檔異常: {e}")


# -------------------------------------------------------------
# 3. 取得全上市股票收盤價與總市值 (TWSE OpenAPI)
# -------------------------------------------------------------
def fetch_twse_market_cap_safe() -> pd.DataFrame:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    stock_day_url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"

    try:
        res = requests.get(stock_day_url, headers=headers, timeout=20)
        if res.status_code == 200:
            stock_data = res.json()
            records = []
            for item in stock_data:
                code = str(item.get("Code", "")).strip()
                name = str(item.get("Name", "")).strip()
                close_str = str(item.get("ClosingPrice", "0")).replace(",", "").strip()
                try:
                    close = float(close_str)
                except ValueError:
                    close = 0.0

                # 僅保留 4 碼普通股，排除 ETF
                if re.match(r"^\d{4}$", code) and not code.startswith("00") and close > 0:
                    records.append({
                        "ticker": code,
                        "name": name,
                        "close": close,
                        "market_cap": close
                    })

            # 抓取股本對照表計算真實市值
            company_url = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
            c_res = requests.get(company_url, headers=headers, timeout=20)
            if c_res.status_code == 200:
                shares_map = {}
                for c in c_res.json():
                    c_code = str(c.get("公司代號", "")).strip()
                    cap_str = str(c.get("實收資本額", "0")).replace(",", "").strip()
                    try:
                        shares_map[c_code] = float(cap_str) / 10.0
                    except ValueError:
                        continue
                
                for r in records:
                    if r["ticker"] in shares_map:
                        r["market_cap"] = r["close"] * shares_map[r["ticker"]]

            return pd.DataFrame(records)
    except Exception as e:
        print(f"抓取證交所數據異常: {e}")

    return pd.DataFrame()


# -------------------------------------------------------------
# 4. 股票過濾器與 0050 換股預測核心
# -------------------------------------------------------------
def is_common_stock(ticker: str) -> bool:
    """排除 00 開頭 ETF、01 開頭受益證券及特別股，僅保留 4 碼純數字普通股"""
    ticker = str(ticker).strip()
    if ticker.startswith("00") or ticker.startswith("01"):
        return False
    return bool(re.match(r"^\d{4}$", ticker))


def analyze_0050_changes(df_market: pd.DataFrame, current_components: set):
    if df_market.empty:
        return pd.DataFrame(), {}

    # 只保留普通股
    df_market["is_stock"] = df_market["ticker"].apply(is_common_stock)
    df_stocks = df_market[df_market["is_stock"]].copy()

    # 依照總市值由大到小排序
    df_sorted = df_stocks.sort_values(by="market_cap", ascending=False).reset_index(drop=True)
    df_sorted["rank"] = df_sorted.index + 1
    
    # 標記是否為現有成分股
    df_sorted["is_current"] = df_sorted["ticker"].isin(current_components)

    # 潛在納入候選：非現有成分股，依市值名次取前 5 大
    potential_additions = df_sorted[~df_sorted["is_current"]].head(5)

    all_ranks_dict = dict(zip(df_sorted["ticker"], df_sorted["rank"]))
    return potential_additions, all_ranks_dict


# -------------------------------------------------------------
# 5. 發送 LINE 推播訊息
# -------------------------------------------------------------
def send_line_alert(channel_token: str, user_id: str, message_text: str):
    config = Configuration(access_token=channel_token)
    with ApiClient(config) as api_client:
        messaging_api = MessagingApi(api_client)
        request = PushMessageRequest(
            to=user_id,
            messages=[TextMessage(text=message_text)]
        )
        messaging_api.push_message(request)


# -------------------------------------------------------------
# 主執行流程
# -------------------------------------------------------------
if __name__ == "__main__":
    LINE_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "你的_LINE_CHANNEL_ACCESS_TOKEN")
    LINE_USER_ID = os.getenv("LINE_USER_ID", "你的_USER_ID")

    print("1. 取得歷史名次紀錄...")
    prev_ranks = load_previous_ranks()

    print(f"2. 載入 0050 成分股清單 (共 {len(CURRENT_0050)} 檔)...")

    print("3. 抓取證交所全市場數據...")
    df_market = fetch_twse_market_cap_safe()

    potential_additions, all_ranks = analyze_0050_changes(df_market, CURRENT_0050)

    # 組裝推播文字
    msg_lines = ["【0050 換股預測-3、6、9、12 月】", ""]
    msg_lines.append("潛在納入候選 Top 5:")

    if not potential_additions.empty:
        for idx, (_, row) in enumerate(potential_additions.iterrows(), 1):
            ticker = row["ticker"]
            name = row["name"]
            current_rank = row["rank"]

            # 比對昨日名次
            if ticker in prev_ranks:
                prev_rank = prev_ranks[ticker]
                if current_rank < prev_rank:
                    rank_str = f"第{current_rank}名↑"
                elif current_rank > prev_rank:
                    rank_str = f"第{current_rank}名↓"
                else:
                    rank_str = f"第{current_rank}名="
            else:
                rank_str = f"第{current_rank}名"

            msg_lines.append(f"  {idx}. {ticker} {name} ({rank_str})")
    else:
        msg_lines.append("  (暫無候選標的)")

    final_msg = "\n".join(msg_lines)
    print("\n" + final_msg + "\n")

    # 發送 Line 通知
    if LINE_ACCESS_TOKEN and LINE_ACCESS_TOKEN != "你的_LINE_CHANNEL_ACCESS_TOKEN":
        try:
            send_line_alert(LINE_ACCESS_TOKEN, LINE_USER_ID, final_msg)
            print("LINE 訊息推播成功！")
        except Exception as e:
            print(f"LINE 推播失敗: {e}")
    else:
        print("未設定 Token，略過 LINE 發送。")

    # 存入今日名次供下次比對
    if all_ranks:
        save_current_ranks(all_ranks)
