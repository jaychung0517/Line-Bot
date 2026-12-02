"""主線 V2 第二輪：波段建置（兩種進場 × 11 種波段出場 × 兩種成本，最長 60 日）。

用法
  python -m research_v2.mainline.build_r2 --data V2_ARTIFACT_DIR --out OUT_DIR [--limit N] [--jobs N]
輸出（含授權衍生逐筆資料，不提交）：events_r2.parquet、trades_r2.parquet、build_r2_manifest.json
"""
import argparse
import json
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.build import features_table, sha256
from research_v2.mainline.events import load_industry, load_panel, load_taiex
from research_v2.mainline.exits import COST_CONS, COST_MAIN, MAX_HOLD_R2, entry_price, simulate_swing
from research_v2.mainline.features import bucketize_r2
from research_v2.mainline.generic_features import generic_features
from research_v2.qa_rules import tick_of

PRE, POST = 130, MAX_HOLD_R2 + 10
ENTRIES = ("OPEN", "LIMIT_TC")
_G = {}


def _init(arrays):
    _G.update(arrays)


def _sim_chunk(rows):
    O, H, L, C, raw_c, code = (_G[k] for k in ("O", "H", "L", "C", "raw_c", "code"))
    out_ev, out_tr = [], []
    for ev_id, r in rows:
        s = max(r - PRE, 0)
        while code[s] != code[r]:
            s += 1
        e = min(r + POST, len(code) - 1)
        while code[e] != code[r]:
            e -= 1
        o, h, l, c = O[s:e + 1], H[s:e + 1], L[s:e + 1], C[s:e + 1]
        i = r - s
        rec = {"ev_id": ev_id, "censored60": e - r < MAX_HOLD_R2}
        for mode in ENTRIES:
            st, px = entry_price(o, h, l, c, i, mode)
            rec["entry_" + mode] = st
            if st != "OK":
                continue
            scale = C[r] / raw_c[r]  # 還原價 ÷ 原始價（T 日）
            tick = float(tick_of(np.array([px / scale]))[0]) * scale
            for name, cost in (("main", COST_MAIN), ("cons", COST_CONS)):
                for x in simulate_swing(o, h, l, c, i, cost, tick, entry=px):
                    out_tr.append((ev_id, mode, name, x["exit_id"], x["status"], x["net_pct"], x["days"],
                                   x["reason"], x["mfe_pct"], x["mae_pct"], px / c[i] - 1))
        out_ev.append(rec)
    return out_ev, out_tr


def run(panel, calendar, taiex, industry, out: Path, limit=0, jobs=4, log=print):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ev, adj = features_table(panel, calendar, taiex, industry, limit, log)
    ev = bucketize_r2(generic_features(adj, ev))
    log(f"特徵完成（{time.time() - t0:.0f}s）")
    arrays = {"O": adj["a_open"].to_numpy(), "H": adj["a_high"].to_numpy(), "L": adj["a_low"].to_numpy(),
              "C": adj["a_close"].to_numpy(), "raw_c": panel["close"].to_numpy(float),
              "code": panel["code"].to_numpy()}
    work = list(zip(ev["ev_id"], ev["row"]))
    chunks = [work[k:k + 500] for k in range(0, len(work), 500)]
    res_ev, res_tr = [], []
    if jobs > 1:
        with Pool(jobs, initializer=_init, initargs=(arrays,)) as pool:
            for n, (a, b) in enumerate(pool.imap(_sim_chunk, chunks), 1):
                res_ev += a; res_tr += b
                if n % 20 == 0:
                    log(f"模擬 {n}/{len(chunks)} 批（{time.time() - t0:.0f}s）")
    else:
        _init(arrays)
        for ch in chunks:
            a, b = _sim_chunk(ch)
            res_ev += a; res_tr += b
    ev = ev.merge(pd.DataFrame(res_ev), on="ev_id", how="left")
    tr = pd.DataFrame(res_tr, columns=["ev_id", "entry", "cost", "exit_id", "status", "net_pct", "days", "reason",
                                       "mfe_pct", "mae_pct", "entry_vs_tclose"])
    tr = tr.merge(ev[["ev_id", "code", "date", "year", "first_in_20d", "censored60"]], on="ev_id")
    ev.to_parquet(out / "events_r2.parquet", index=False)
    tr.to_parquet(out / "trades_r2.parquet", index=False)
    log(f"完成：事件 {len(ev):,}、OPEN 成交 {int((ev['entry_OPEN'] == 'OK').sum()):,}、"
        f"LIMIT_TC 成交 {int((ev['entry_LIMIT_TC'] == 'OK').sum()):,}、交易列 {len(tr):,}（{time.time() - t0:.0f}s）")
    return ev, tr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    data = Path(a.data)
    panel, cal = load_panel(data, Path(a.factors))
    ev, tr = run(panel, cal, load_taiex(data), load_industry(data / "supplementary" / "finmind_TaiwanStockInfo.json"),
                 Path(a.out), a.limit, a.jobs)
    man = {"inputs": {"stock_daily.parquet": sha256(data / "stock_daily.parquet"),
                      "adj_factors.parquet": sha256(Path(a.factors))},
           "events": int(len(ev)), "open_filled": int((ev["entry_OPEN"] == "OK").sum()),
           "limit_tc_filled": int((ev["entry_LIMIT_TC"] == "OK").sum()), "trade_rows": int(len(tr))}
    (Path(a.out) / "build_r2_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    print(json.dumps(man, ensure_ascii=False))


if __name__ == "__main__":
    main()
