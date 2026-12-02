"""第二輪補充檢查：只看 2015 年以後（正 2 為實際價格）各做法族的逐年滾動成績與代表組合。"""
import sys

import pandas as pd

from research_index.engine import metrics
from research_index.study import prepare, run_one
from research_index.study2 import configs, walk_forward_chain


def main(series_path):
    full, mask = prepare(pd.read_parquet(series_path))
    f = full[["date", "taiex_close"]]
    curves, fam = {}, {}
    for fa, name, t, tr, init in configs(f):
        curves[name], fam[name] = run_one(full, mask, t, tr, init), fa
    sub = lambda c: c[c["date"] >= "2015-01-01"].reset_index(drop=True)
    rows = []
    for name in ("永遠抱 0050", "永遠抱正 2", "EMA60｜之下留0%｜緩衝2%", "EMA120｜目標25%", "EMA120｜目標20%",
                 "EMA120｜之上1.5倍｜之下全現金", "EMA120｜之上2倍｜之下全現金", "EMA60｜之上2倍｜之下全現金"):
        m = metrics(sub(curves[name]))
        rows.append({"做法": name, "年化%": round(m["cagr"], 2), "最大回落%": round(m["max_dd"], 2),
                     "最差年%": round(m["worst_year"], 2)})
    for fa in ("A 切換法", "B 趨勢濾網", "C 趨勢＋槓桿", "D 波動調整", "E 波動＋趨勢"):
        _, ch = walk_forward_chain({k: v for k, v in curves.items() if fam[k] == fa})
        m = metrics(sub(ch))
        rows.append({"做法": f"{fa}（逐年滾動）", "年化%": round(m["cagr"], 2), "最大回落%": round(m["max_dd"], 2),
                     "最差年%": round(m["worst_year"], 2)})
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
