"""第七輪主結果：python -m research_index.r7.study7 --out OUT_DIR（資料位置見 core.load）。"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.r7.core import FILL, group_ret, load, run, stats, walk_forward, weights
from research_index.r7.sig import b_state, bottom, ema, i_expo, rvol
from research_index.r7.strategies7 import shock_vote, tom_days, tom_overlay, versions
from research_index.strategies5 import KINDS, bottom_episodes

NAMES = ["現行", "V1", "V2", "V3", "V4", "V5"]
COLS = {"cagr": "年化%", "mdd": "最大回落%", "worst_y": "最差年%", "pf_t": "獲利因子(每筆)", "pf_m": "獲利因子(月)",
        "pf_d": "獲利因子(日)", "mar": "年化÷回落", "sharpe": "夏普", "sortino": "索提諾", "cagr15": "2015後年化%",
        "mdd15": "2015後回落%", "uw_days": "最長套牢(交易日)", "uw_pct": "低於前高時間%", "tpy": "ETF調整/年"}


def wf_combos(D, lev_opts=(1.5, 1.8, 2.0)):
    """第六輪同一組 18 個底部參數（6 種底部定義 × 3 種倍數），每個版本各自逐年滾動。"""
    f = pd.DataFrame({"date": D.date, "taiex_close": D.c})
    c = D.c
    b, s = b_state(c), shock_vote(c)
    e_i = i_expo(b, c > ema(c, 200), rvol(c))
    half, gate = np.where(s, 0.5, 1.0), b & ~s
    out = {k: [] for k in NAMES}
    for (kind, x), lev in itertools.product(KINDS, lev_opts):
        on = bottom_episodes(f, kind, x) & b
        e = np.where(on, np.maximum(e_i, lev), e_i)
        out["現行"].append((e, 0.0, gate))
        out["V1"].append((e * half, 0.0, gate))
        out["V2"].append((np.where(on, lev, b * 1.0) * ~s, 0.0, gate))
        out["V3"].append((e * half, 0.5, gate))
        out["V4"].append((e * half, 1.0, gate))
        out["V5"].append((np.where(on, np.maximum(e, 1.5 * lev), e) * half, 1.0, gate))
    return out


def curve(D, v, fill, cost=1.0, margin=0.0):
    e, q, gate = v
    W = weights(e)
    W[:, :2] *= 1 - margin
    r, t = run(D, W, fill, costmult=cost)
    if q:
        rtx = (1 + D.Ron[:, 4]) * (1 + D.Rid[:, 4]) - 1
        r = r + tom_overlay(tom_days(D.date), gate, q, rtx, 0.00014 * cost)[D.start:]
    return r, t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    D = load()
    dt = D.date[D.start:]
    i6 = dt >= "2006"
    V, combos = versions(D.c), wf_combos(D)
    rows, yearly, daily = [], {}, {}
    for fill in FILL:
        for k in NAMES:
            r, t = curve(D, V[k], fill)
            st = stats(r[i6], dt[i6], t[i6], V[k][0][D.start:][i6])
            a = stats(r, dt)
            wf, _ = walk_forward(np.array([curve(D, v, fill)[0] for v in combos[k]]).T, dt)
            w = stats(wf, dt[i6])
            rows.append({"成交": fill, "版本": k, **{z: st[y] for y, z in COLS.items()}, "2000起年化%": a["cagr"], "2000起回落%": a["mdd"],
                         **{"滾動" + COLS[y]: w[y] for y in ("cagr", "mdd", "worst_y", "pf_m", "mar", "sharpe", "cagr15", "mdd15")}})
            daily[f"{fill}_{k}"] = r
            if fill == "open1":
                yearly[k] = group_ret(r, pd.Series(dt).str[:4]) * 100
    T = pd.DataFrame(rows).round(2)
    T.to_csv(out / "summary.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(yearly).round(1).to_csv(out / "yearly_open1.csv", encoding="utf-8-sig")
    pd.DataFrame(daily, index=dt).to_csv(out / "daily_returns.csv", float_format="%.6f")
    s = []
    for k in NAMES:
        q = V[k][1]
        for nm, kw in (("成本×2", {"cost": 2}), ("成本×3", {"cost": 3}), ("現金保留（期貨名目的20%）", {"margin": 0.2 * (q + (1 if k == "V5" else 0))})):
            if "現金" in nm and not q:
                continue
            r, _ = curve(D, V[k], "open1", **kw)
            x = stats(r[i6], dt[i6])
            s.append({"版本": k, "情境": nm, **{COLS[y]: x[y] for y in ("cagr", "mdd", "worst_y", "pf_m", "mar", "cagr15")}})
    pd.DataFrame(s).round(2).to_csv(out / "stress_open1.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"date": D.date, "close": D.c, "B": b_state(D.c), "急跌警報": shock_vote(D.c), "底部": bottom(D.c),
                  **{k: V[k][0] for k in NAMES}}).to_csv(out / "signals.csv", index=False)
    pd.set_option("display.width", 300, "display.max_columns", 50)
    print(T.to_string(index=False))
    print(pd.DataFrame(s).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
