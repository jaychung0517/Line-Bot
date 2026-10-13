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
# 2. 取得 0050 成分股：優先連線 Yahoo Finance 全球 API (免擋海外IP)
# -------------------------------------------------------------
def fetch_0050_components() -> tuple[set, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    # 管道 1：Yahoo Finance 全球 API (0050 持股明細，完全支援海外伺服器)
    yahoo_url = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/0050.TW?modules=topHoldings"
    try:
        res = requests.get(yahoo_url, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            holdings = data.get("quoteSummary", {}).get("result", [{}])[0].get("topHoldings", {}).get("holdings", [])
            stocks = set()
            for h in holdings:
                symbol = h.get("symbol", "").split(".")[0]
                if re.match(r"^\d{4}$", symbol):
                    stocks.add(symbol)
            if len(stocks) >= 40:
                print(f"成功自 Yahoo Finance 即時同步 0050 成分股 (共 {len(stocks)} 檔)")
                return stocks, f"Yahoo即時同步 ({len(stocks)}檔)"
    except Exception as e:
        print(f"Yahoo Finance 端點略過: {e}")

    # 管道 2：期交所端點 (備用嘗試)
    taifex_url = "https://www.taifex.com.tw/cht/2/weightedPropertion"
    try:
        res = requests.get(taifex_url, headers=headers, timeout=8)
        if res.status_code == 200:
            matches = re.findall(r"<td>(\d{4})</td>", res.text)
            if matches:
                stocks = set(matches[:50])
                if len(stocks) >= 48:
                    print(f"成功自期交所端點同步 0050 成分股 (共 {len(stocks)} 檔)")
                    return stocks, f"官方即時同步 ({len(stocks)}檔)"
    except Exception as e:
        print(f"期交所連線略過: {e}")

    # 管道 3：最新 0050 官方靜態清單 (已補齊 2383台光電、3017奇鋐、3037欣興 等全部 50 檔)
    fallback_50 = {
        "1101", "1216", "1301", "1303", "1326", "1590", "2002", "2207", "2303", "2308",
        "2317", "2327", "2330", "2345", "2357", "2379", "2382", "2383", "2395", "2408",
        "2412", "2454", "2603", "2609", "2615", "2801", "2880", "2881", "2882", "2883",
        "2884", "2885", "2886", "2887", "2890", "2891", "2892", "2912", "3008", "3017",
        "3034", "3037", "3045", "3231", "3661", "3711", "4904", "4938", "5871", "5880"
    }
    print("外部連線受限，採用最新靜態備援名單。")
    return fallback_50, "靜態備援名單"

# -------------------------------------------------------------
# 3. 取得全上市股票市值 (高容錯版)
# -------------------------------------------------------------
def fetch_twse_market_cap_safe() -> pd.DataFrame:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    
    # 管道 A：證交所 OpenAPI 盤後收盤總市值表 (直接給予市值，不需分段計算)
    url = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_d"
    # 若直接抓取收盤日報
    stock_day_url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"

    try:
        # 先抓取全股票基本行情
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

                # 排除 ETF 與非 4 碼普通股
                if re.match(r"^\d{4}$", code) and not code.startswith("00") and close > 0:
                    records.append({
                        "ticker": code,
                        "name": name,
                        "close": close,
                        # 備援市值估算權重
                        "market_cap": close
                    })

            # 抓取股本對照表加權計算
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
                
                # 計算真實市值
                for r in records:
                    if r["ticker"] in shares_map:
                        r["market_cap"] = r["close"] * shares_map[r["ticker"]]

            return pd.DataFrame(records)
    except Exception as e:
        print(f"抓取證交所資料發生異常: {e}")

    return pd.DataFrame()


# -------------------------------------------------------------
# 4. 0050 換股預測核心
# -------------------------------------------------------------
def analyze_0050_changes(df_market: pd.DataFrame, current_components: set):
    if df_market.empty:
        return pd.DataFrame(), {}

    # 依照總市值由大到小排序
    df_sorted = df_market.sort_values(by="market_cap", ascending=False).reset_index(drop=True)
    df_sorted["rank"] = df_sorted.index + 1
    
    # 標記是否為現有成分股
    df_sorted["is_current"] = df_sorted["ticker"].isin(current_components)

    # 潛在納入候選：非現有成分股，依名次取前 5 大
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

    print("2. 取得 0050 成分股清單...")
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
        msg_lines.append("  (暫時無法取得候選名單，請稍後重試)")

    if "備援" in source_note:
        msg_lines.append(f"\n⚠️ 提示：0050比對採用【{source_note}】")
    else:
        msg_lines.append(f"\n來源：{source_note}")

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
