"""大盤 B＋I＋底部的影子紀錄：每天的狀態、目標配置、調整原因，以及調整後「隔天開盤／收盤」的 0050、正2 價格。

每次都用完整歷史重算（和主程式 index_strategy 同一套計算），所以不依賴狀態檔。
用來比較「隔天開盤成交」（實際做法）與回測假設的「隔天收盤成交」差多少。
用法：python -m research_v2.shadow.index_log --out shadow_out
"""
import argparse
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

import index_strategy as ix

LOG_FROM = "2026-10-01"
ETFS = {"0050": "0050.TW", "00631L": "00631L.TW"}
COLS = ["date", "close", "b", "bottom_on", "vol20", "expo", "w_0050", "w_l2", "w_cash", "change", "reason",
        "trade_date", "o_0050", "c_0050", "o_00631L", "c_00631L", "gap_open_vs_close"]


def etf_prices(start: str) -> dict:
    """{代碼: DataFrame(date, Open, Close)}：先用 FinMind，失敗改 Yahoo；都抓不到的代碼略過。"""
    out = {}
    for code, t in ETFS.items():
        try:
            url = (f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id={code}"
                   f"&start_date={start}")
            d = pd.DataFrame(ix._get_json(url, 60).get("data", []))
            if len(d):
                out[code] = d.rename(columns={"open": "Open", "close": "Close"})[["date", "Open", "Close"]]
                continue
        except Exception as e:  # noqa: BLE001
            print(f"FinMind {code} 失敗：{e}")
        try:
            import yfinance as yf
            y = yf.download(t, start=start, progress=False, auto_adjust=False)
            if len(y):
                out[code] = pd.DataFrame({"date": pd.DatetimeIndex(y.index).strftime("%Y-%m-%d"),
                                          "Open": y["Open"].squeeze().to_numpy(), "Close": y["Close"].squeeze().to_numpy()})
        except Exception as e:  # noqa: BLE001
            print(f"Yahoo {t} 失敗：{e}")
    return out


def build(hist: pd.DataFrame, prices: dict, log_from: str = LOG_FROM) -> pd.DataFrame:
    st = ix.compute(hist["date"], hist["close"])
    rows = []
    for i in range(1, len(st)):
        r, p = st.iloc[i], st.iloc[i - 1]
        if r["date"] < log_from:
            continue
        change = abs(r["expo"] - p["expo"]) > 1e-9
        row = {"date": r["date"], "close": round(float(r["close"]), 2), "b": bool(r["b"]),
               "bottom_on": bool(r["on"]), "vol20": round(float(r["vol20"]), 1), "expo": round(float(r["expo"]), 3),
               "w_0050": round(float(r["w_50"]), 3), "w_l2": round(float(r["w_l2"]), 3),
               "w_cash": round(float(r["w_cash"]), 3), "change": change,
               "reason": ix.reason_text(st.iloc[: i + 1]) if change else ""}
        if change:
            row.update(_fill(r["date"], prices, r, p))
        rows.append(row)
    return pd.DataFrame(rows, columns=COLS)


def _fill(date: str, prices: dict, r, p) -> dict:
    """調整後下一個交易日的開盤／收盤，以及「開盤成交 vs 收盤成交」對當天報酬的差（%，按調整的部位加權）。"""
    out = {}
    nxt = None
    for code, df in prices.items():
        later = df[df["date"] > date]
        if len(later):
            nxt = nxt or later.iloc[0]["date"]
            k = later[later["date"] == nxt]
            if len(k):
                out[f"o_{code}"], out[f"c_{code}"] = round(float(k.iloc[0]["Open"]), 2), round(float(k.iloc[0]["Close"]), 2)
    if nxt:
        out["trade_date"] = nxt
        # 開盤就換：買進部位多賺（收/開−1）、賣出部位少賺；差額 = Σ Δ權重 ×（收/開−1）
        gap = 0.0
        for code, w in (("0050", "w_50"), ("00631L", "w_l2")):
            dw = r[w] - p[w]
            o, c = out.get(f"o_{code}"), out.get(f"c_{code}")
            if abs(dw) < 1e-9:
                continue
            if not (o and c):                 # 有換到這檔卻沒有價格 → 不算差額
                gap = np.nan
                break
            gap += dw * (c / o - 1) * 100
        out["gap_open_vs_close"] = round(gap, 3) if np.isfinite(gap) else np.nan
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--today", default=None)
    a = ap.parse_args()
    today = a.today or (dt.datetime.utcnow() + dt.timedelta(hours=8)).strftime("%Y-%m-%d")
    hist, src = ix.load_history(today)
    log = build(hist, etf_prices(LOG_FROM))
    Path(a.out).mkdir(parents=True, exist_ok=True)
    log.to_csv(Path(a.out) / "index_log.csv", index=False)
    print(f"大盤紀錄 {len(log)} 天（資料：{src}，最後 {hist['date'].iloc[-1]}），調整 {int(log['change'].sum())} 次")


if __name__ == "__main__":
    main()
