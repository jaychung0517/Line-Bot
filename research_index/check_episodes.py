"""第三輪補充：加槓桿每一段的輸贏大小（失敗時平均虧多少、成功時平均賺多少）。"""
import sys

import numpy as np
import pandas as pd

from research_index.study import prepare, run_one
from research_index.strategies import trend_lever, vol_trend
from research_index.strategies3 import event_vol_trend, lever_episodes, regime_ladder


def main(path):
    full, mask = prepare(pd.read_parquet(path))
    f = full[["date", "taiex_close"]]
    cases = {"E 每5日（EMA120、目標25%）": vol_trend(f, 120, 25),
             "F 事件門檻20%（EMA120、目標25%、正2）": event_vol_trend(f, 120, 0.0, 25, "20d", 0.2),
             "F 事件門檻20%（EMA120、目標25%、期貨）": event_vol_trend(f, 120, 0.0, 25, "20d", 0.2, vehicle="tx"),
             "G 市況階梯（EMA120、18/30%、最高2倍、期貨）": regime_ladder(f, 120, 0.0, 18, 30, 2.0, 0.0, vehicle="tx"),
             "C 趨勢＋槓桿（EMA120、2倍、之下現金）": trend_lever(f, 120, 2.0, "cash")}
    for name, (t, tr) in cases.items():
        c = run_one(full, mask, t, tr, {"w_50": 1.0})
        ep = lever_episodes(c)
        w, l = ep[ep["ret"] > 0], ep[ep["ret"] <= 0]
        print(f"{name}: {len(ep)} 段；失敗 {len(l) / len(ep):.0%}；失敗平均 {l['ret'].mean() * 100:.1f}%"
              f"（最差 {l['ret'].min() * 100:.1f}%）；成功平均 +{w['ret'].mean() * 100:.1f}%；"
              f"每段中位天數 {ep['days'].median():.0f}；失敗中虧損 >5% 的段數 {(l['ret'] < -0.05).sum()}")


if __name__ == "__main__":
    main(sys.argv[1])
