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
    if not current_ranks:
        return
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(current_ranks, f, ensure_ascii=False, indent=2)
        print("今日名次已成功存檔。")
    except Exception as e:
        print(f"存檔異常: {e}")


# -------------------------------------------------------------
# 2. 取得 0050 最新 50 檔成分股 (完整同步官方名冊)
# -------------------------------------------------------------
def fetch_0050_components() -> tuple[set, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*"
    }

    # 管道 1：玩股網 / 官方鏡像公開 API 端點 (不擋國外 IP)
    try:
        api_url = "https://www.wantgoo.com/investor/etf/0050/stocks"
        res = requests.get(api_url, headers=headers, timeout=8)
        if res.status_code == 200:
            data = res.json()
            stocks = set()
            for item in data:
                code = str(item.get("id") or item.get("stockNo") or "").strip()
                if re.match(r"^\d{4}$", code):
                    stocks.add(code)
            if len(stocks) >= 48:
                print(f"成功自即時行情鏡像同步 0050 成分股 (共 {len(stocks)} 檔)")
                return stocks, f"官方鏡像同步 ({len(stocks)}檔)"
    except Exception as e:
        print(f"鏡像 API 略過: {e}")

    # 管道 2：最新官方審核生效之 0050 完整 50 檔成分股
    # (已包含：鴻勁7769、台光電2383、奇鋐3017、欣興3037、金像電2368、京元電2449 等)
    latest_official_50 = {
        "1216", "1301", "1303", "1326", "2002", "2059", "2301", "2303", "2308", "2317",
        "2327", "2330", "2344", "2345", "2357", "2360", "2368", "2382", "2383", "2395",
        "2408", "2412", "2449", "2454", "2603", "2880", "2881", "2882", "2883", "2884",
        "2885", "2886", "2887", "2890", "2891", "2892", "3008", "3017", "3037", "3045",
        "3231", "3443", "3653", "3665", "3711", "4904", "4958", "5880", "6669", "7769"
    }

    print("採用最新 0050 官方成分股清單進行精準比對。")
    return latest_official_50, "最新官方成分股 (50檔)"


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

                if re.match(r"^\d{4}$", code) and not code.startswith("00") and close > 0:
                    records.append({
                        "ticker": code,
                        "name": name,
                        "close": close,
                        "market_cap": close
                    })

            # 抓取資本額換算發行股數以求得真實市值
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
    
    # 標記是否為現有成分股 (比對最新 0050 清單)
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

    print("2. 取得 0050 最新 50 檔成分股名單...")
    current_0050, source_note = fetch_0050_components()

    print("3. 抓取證交所全市場數據...")
    df_market = fetch_twse_market_cap_safe()

    potential_additions, all_ranks = analyze_0050_changes(df_market, current_0050)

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

    msg_lines.append(f"\n名單校驗：{source_note}")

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

    # 存入今日名次
    if all_ranks:
        save_current_ranks(all_ranks)
