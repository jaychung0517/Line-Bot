"""探索性分析（2026-12-02，回答使用者問題用，非正式檢驗）。

A. 第一輪卡 1 的門檻敏感度：一次只動一個條件的門檻，看結果是否仍成立（保守成本、SL10_TP20）。
B. 大盤時機 × 0050：加權指數近 20 日跌幅達門檻的次日開盤買 0050（含息還原），持有 N 日；部位不重疊。
   與 0050 買進持有比較總報酬、在場時間、最大回落。

用法
  python -m research_v2.mainline.explore_20261202 --build ROUND1_BUILD --data V2_ARTIFACT_DIR
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.metrics import summarize
from research_v2.mainline.study_a import load_inputs

ETF_BUY, ETF_SELL = 0.001425 * 0.28, 0.001425 * 0.28 + 0.001  # ETF 證交稅 0.1%


def card1_sensitivity(build: Path) -> pd.DataFrame:
    ev, _ = load_inputs(build)
    tr = pd.read_parquet(build / "trades.parquet", columns=["ev_id", "cost", "exit_id", "status", "net_pct"])
    t = tr[(tr["cost"] == "cons") & (tr["exit_id"] == "SL10_TP20") & (tr["status"] == "OK")].set_index("ev_id")["net_pct"]
    ev["v"] = ev["ev_id"].map(t)
    base = dict(pos=80, dev_lo=5, dev_hi=10, slope=2, gap=0)
    grid = {"pos": [70, 75, 80, 85, 90], "dev_lo": [3, 4, 5, 6], "dev_hi": [8, 10, 12, 15],
            "slope": [1, 1.5, 2, 2.5, 3], "gap": [-0.5, 0, 0.5, 1]}
    rows = []
    for key, vals in grid.items():
        for val in vals:
            p = {**base, key: val}
            m = ((ev["pos252_t"] >= p["pos"]) & (ev["dev_ema20_t"] > p["dev_lo"]) & (ev["dev_ema20_t"] <= p["dev_hi"])
                 & (ev["ema20_slope5_t"] > p["slope"]) & (ev["gap_t1"] <= p["gap"]) & ev["v"].notna())
            s = summarize(ev.loc[m, ["date", "year", "code", "v"]].rename(columns={"v": "net_pct"}).assign(days=0))
            rows.append({"變動": key, "值": val, "是否基準": p == base, "n": s["n"], "平均": s["mean"],
                         "刪前5%": s["mean_drop_top5"], "正報酬年比例": s["pos_year_ratio"], "最差年": s["worst_year_mean"]})
    return pd.DataFrame(rows)


def etf_timing(data: Path, factors: Path, code="0050") -> pd.DataFrame:
    from research_v2.mainline.events import load_taiex
    px = pd.read_parquet(data / "stock_daily.parquet", columns=["code", "date", "open", "close"])
    px = px[px["code"] == code].sort_values("date").reset_index(drop=True)
    f = pd.read_parquet(factors)
    f = f[f["code"] == code]
    px = px.merge(f, on=["code", "date"], how="left").fillna({"factor": 1.0})
    cum = np.cumprod(px["factor"].to_numpy()[::-1])[::-1]
    mult = np.append(cum[1:], 1.0)                     # 事件日之前的價格乘上之後所有係數
    px["ao"], px["ac"] = px["open"] * mult, px["close"] * mult
    tx = load_taiex(data).set_index("date")["close"]
    px["r20"] = px["date"].map((tx / tx.shift(20) - 1) * 100)
    rows = []
    bh = px["ac"].iloc[-1] / px["ao"].iloc[1] - 1
    eq_bh = px["ac"] / px["ao"].iloc[1]
    dd_bh = float((eq_bh / eq_bh.cummax() - 1).min())
    rows.append({"策略": f"{code} 買進持有", "交易次數": 1, "在場比例": 1.0, "總報酬%": bh * 100,
                 "年化%": ((1 + bh) ** (252 / len(px)) - 1) * 100, "最大回落%": dd_bh * 100, "每筆平均%": np.nan})
    for thr in (-3, -5, -7, -10):
        for hold in (20, 30, 60):
            i, eq, trades, inmkt = 0, 1.0, [], 0
            curve = np.ones(len(px))
            while i < len(px) - 1:
                if px["r20"].iloc[i] <= thr and i + 1 + hold < len(px):
                    b = px["ao"].iloc[i + 1] * (1 + ETF_BUY)
                    path = px["ac"].iloc[i + 1:i + 1 + hold].to_numpy() / b
                    curve[i + 1:i + 1 + hold] = eq * path
                    s = px["ac"].iloc[i + hold] * (1 - ETF_SELL)
                    r = s / b - 1
                    trades.append(r)
                    eq *= 1 + r
                    inmkt += hold
                    curve[i + 1 + hold:] = eq
                    i += hold + 1
                else:
                    curve[i + 1:] = eq
                    i += 1
            dd = float((curve / np.maximum.accumulate(curve) - 1).min())
            rows.append({"策略": f"大盤20日跌≤{thr}% 買 {code} 持有{hold}日", "交易次數": len(trades),
                         "在場比例": inmkt / len(px), "總報酬%": (eq - 1) * 100,
                         "年化%": (eq ** (252 / len(px)) - 1) * 100, "最大回落%": dd * 100,
                         "每筆平均%": np.mean(trades) * 100 if trades else np.nan})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    a = ap.parse_args()
    pd.set_option("display.width", 200)
    print(card1_sensitivity(Path(a.build)).round(2).to_string())
    print(etf_timing(Path(a.data), Path(a.factors)).round(2).to_string())


if __name__ == "__main__":
    main()
