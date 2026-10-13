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
# 2. 取得 0050 成分股：優先連線證交所/官方端點，失敗則走備援
# -------------------------------------------------------------
def fetch_0050_components() -> tuple[set, str]:
    """
    回傳: (成分股集合, 來源備註字串)
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*"
    }

    # 管道 1：證交所官方 ETF 持股/基本資料查詢端點
    twse_etf_url = "https://www.twse.com.tw/rwd/zh/ETF/etfDiv?etfNo=0050"
    try:
        res = requests.get(twse_etf_url, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            # 若證交所格式正常解析
            raw_list = data.get("data", [])
            stocks = set()
            for row in raw_list:
                # 第一個欄位通常為股票代號
                code = str(row[0]).strip() if isinstance(row, list) and len(row) > 0 else ""
                if re.match(r"^\d{4}$", code):
                    stocks.add(code)
            if len(stocks) == 50:
                print(f"成功自證交所官方同步 0050 成分股 (共 50 檔)")
                return stocks, "官方即時同步 (50檔)"
    except Exception as e:
        print(f"證交所成分股接口連線略過: {e}")

    # 管道 2：元大投信官方 API
    yuanta_url = "https://www.yuantafunds.com/api/fund/holding"
    try:
        res = requests.get(yuanta_url, params={"fundCode": "1066"}, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            holding_list = data.get("data", []) if isinstance(data, dict) else data
            if isinstance(holding_list, dict):
                holding_list = holding_list.get("list", []) or holding_list.get("holdings", [])
            stocks = set()
            for item in holding_list:
                code = str(item.get("stockCode") or item.get("symbol") or item.get("code") or "").strip()
                if re.match(r"^\d{4}$", code):
                    stocks.add(code)
            if len(stocks) >= 45:
                print(f"成功自元大投信官網同步 0050 成分股 (共 {len(stocks)} 檔)")
                return stocks, f"元大投信官網 ({len(stocks)}檔)"
    except Exception as e:
        print(f"元大官網成分股連線略過: {e}")

    # 管道 3：若前兩者皆連線失敗，啟用靜態備援清單
    fallback_50 = {
        "1101", "1216", "1301", "1303", "1326", "1590", "2002", "2207", "2303", "2308",
        "2317", "2327", "2330", "2345", "2357", "2379", "2382", "2383", "2395", "2408",
        "2412", "2454", "2603", "2609", "2615", "2801", "2880", "2881", "2882", "2883",
        "2884", "2885", "2886", "2887", "2890", "2891", "2892", "2912", "3008", "3017",
        "3034", "3037", "3045", "3231", "3661", "3711", "4904", "4938", "5871", "5880"
    }
    print("網路接口皆異常，採用靜態備援名單。")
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
    price_url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
    records = []
    try:
        p_res = requests.get(price_url, headers=headers, timeout=15)
        if p_res.status_code == 200:
            for item in p_res.json():
                code = str(item.get("Code", "")).strip()
                name = str(item.get("Name", "")).strip()
                close_str = str(item.get("ClosingPrice", "0")).replace(",", "").strip()
                try:
                    close = float(close_str)
                except ValueError:
                    continue

                if code in shares_map and close > 0:
                    market_cap = close * shares_map[code]
                    records.append({
                        "ticker": code,
                        "name": name,
                        "close": close,
                        "market_cap": market_cap
                    })
            return pd.DataFrame(records)
    except Exception as e:
        print(f"收盤行情資料讀取失敗: {e}")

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
    df_market["is_stock"] = df_market["ticker"].apply(is_common_stock)
    df_stocks = df_market[df_market["is_stock"]].copy()

    # 依照總市值由大到小排序
    df_sorted = df_stocks.sort_values(by="market_cap", ascending=False).reset_index(drop=True)
    df_sorted["rank"] = df_sorted.index + 1
    
    # 標記是否為現有 0050 成分股
    df_sorted["is_current"] = df_sorted["ticker"].isin(current_components)

    # 潛在納入候選：非現有成分股，依全市場名次取前 5 大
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

    print("2. 取得 0050 最新成分股清單...")
    current_0050, source_note = fetch_0050_components()

    print("3. 抓取證交所全市場真實收盤價並計算市值...")
    df_market = fetch_twse_real_market_cap()

    if df_market.empty:
        print("無法取得全市場資料，中斷執行。")
        exit(1)

    print("4. 執行 0050 換股模型分析...")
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
                if current_rank < prev_rank:      # 名次數字變小 = 排名上升
                    rank_str = f"第{current_rank}名↑"
                elif current_rank > prev_rank:    # 名次數字變大 = 排名下降
                    rank_str = f"第{current_rank}名↓"
                else:
                    rank_str = f"第{current_rank}名="
            else:
                rank_str = f"第{current_rank}名"

            msg_lines.append(f"  {idx}. {ticker} {name} ({rank_str})")
    else:
        msg_lines.append("  (暫無候選標的)")

    # 備援名單狀態註記
    if "備援" in source_note:
        msg_lines.append(f"\n⚠️ 提示：0050比對採用【{source_note}】")
    else:
        msg_lines.append(f"\n來源：{source_note}")

    final_msg = "\n".join(msg_lines)
    print("\n" + final_msg + "\n")

    # 發送 Line 通知
    if LINE_ACCESS_TOKEN != "你的_LINE_CHANNEL_ACCESS_TOKEN":
        send_line_alert(LINE_ACCESS_TOKEN, LINE_USER_ID, final_msg)
        print("LINE 訊息推播成功！")
    else:
        print("本地測試未提供 Token，已略過 LINE 發送。")

    # 存入今日名次
    save_current_ranks(all_ranks)
