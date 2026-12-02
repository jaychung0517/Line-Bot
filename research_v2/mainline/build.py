"""主線 V2：全量建置事件特徵表與逐筆交易表（規格 §4.7）。

用法
  python -m research_v2.mainline.build --data V2_ARTIFACT_DIR --factors research_v2/data/adj_factors.parquet \
      --out OUT_DIR [--limit N] [--jobs N]
輸出（含授權衍生逐筆資料，不提交 GitHub）
  events_features.parquet：每事件一列（流動性、乾淨、暖機 252 根），含特徵、分段、entry_status、censored
  trades.parquet：事件 × 出場 × 成本情境（main／cons）
  build_manifest.json
"""
import argparse
import hashlib
import json
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.events import build_events, load_industry, load_panel, load_taiex
from research_v2.mainline.exits import COST_CONS, COST_MAIN, entry_status, simulate_all
from research_v2.mainline.features import bucketize, market_features, pit_adjusted, stock_features
from research_v2.mainline.heat import attach_heat, bucket_heat_b, industry_heat
from research_v2.qa_rules import tick_of

PRE, POST = 130, 45
_G = {}


def _init(arrays):
    _G.update(arrays)


def _sim_chunk(rows):
    O, H, L, C, raw_o, code = (_G[k] for k in ("O", "H", "L", "C", "raw_o", "code"))
    out_ev, out_tr = [], []
    for ev_id, r in rows:
        s = r - PRE
        while code[s] != code[r]:
            s += 1
        e = r + POST
        while e >= len(code) or code[e] != code[r]:
            e -= 1
        o, h, l, c = O[s:e + 1], H[s:e + 1], L[s:e + 1], C[s:e + 1]
        i = r - s
        st = entry_status(o, h, l, c, i)
        out_ev.append((ev_id, st))
        if st != "OK":
            continue
        tick = tick_of(np.array([raw_o[r + 1]]))[0] * (O[r + 1] / raw_o[r + 1])
        for name, cost in (("main", COST_MAIN), ("cons", COST_CONS)):
            for x in simulate_all(o, h, l, c, i, cost, tick):
                out_tr.append((ev_id, name, x["exit_id"], x["status"], x["net_pct"], x["days"], x["reason"],
                               x["mfe_pct"], x["mae_pct"]))
    return out_ev, out_tr


def features_table(panel, calendar, taiex, industry, limit=0, log=print):
    """事件篩選＋全部特徵與分段；回傳 (ev, adj)。第一輪與第二輪共用。"""
    t0 = time.time()
    ev_all = build_events(panel, calendar)
    liquid = ev_all[ev_all["liquid"]]
    sel = liquid[liquid["clean"] & liquid["warm252"]].reset_index(drop=True)
    if limit:
        sel = sel.sample(min(limit, len(sel)), random_state=1).sort_values("row").reset_index(drop=True)
    log(f"事件：全部 {len(ev_all):,}、流動性 {len(liquid):,}、乾淨且暖機 {len(sel):,}（{time.time() - t0:.0f}s）")
    adj = pit_adjusted(panel)
    ev = stock_features(adj, sel)
    mkt = market_features(taiex)
    ev = ev.merge(mkt, on="date", how="left")
    heat = industry_heat(adj, industry, liquid[["code", "date"]], mkt)
    ev = attach_heat(ev, heat, industry)
    ev = bucketize(ev)
    ev["heat_b_b"] = bucket_heat_b(ev, "heat_b_vw")
    ev["heat_b_ew_b"] = bucket_heat_b(ev, "heat_b_ew")
    ev["heat_c_b"] = bucket_heat_b(ev, "heat_c_ratio")  # 大產業家數多，改用占產業家數比例的全期五分位
    ev["ev_id"] = np.arange(len(ev))
    return ev, adj


def run(panel: pd.DataFrame, calendar: list[str], taiex: pd.DataFrame, industry: pd.DataFrame, out: Path,
        limit: int = 0, jobs: int = 4, log=print) -> tuple[pd.DataFrame, pd.DataFrame]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ev, adj = features_table(panel, calendar, taiex, industry, limit, log)
    log(f"特徵完成（{time.time() - t0:.0f}s）")
    arrays = {"O": adj["a_open"].to_numpy(), "H": adj["a_high"].to_numpy(), "L": adj["a_low"].to_numpy(),
              "C": adj["a_close"].to_numpy(), "raw_o": panel["open"].to_numpy(float), "code": panel["code"].to_numpy()}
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
    st = dict(res_ev)
    ev["entry_status"] = ev["ev_id"].map(st)
    tr = pd.DataFrame(res_tr, columns=["ev_id", "cost", "exit_id", "status", "net_pct", "days", "reason",
                                       "mfe_pct", "mae_pct"])
    tr = tr.merge(ev[["ev_id", "code", "date", "year", "first_in_20d", "censored"]], on="ev_id")
    ev.to_parquet(out / "events_features.parquet", index=False)
    tr.to_parquet(out / "trades.parquet", index=False)
    log(f"完成：事件 {len(ev):,}、進場 {int((ev['entry_status'] == 'OK').sum()):,}、交易列 {len(tr):,}"
        f"（{time.time() - t0:.0f}s）")
    return ev, tr


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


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
    industry = load_industry(data / "supplementary" / "finmind_TaiwanStockInfo.json")
    taiex = load_taiex(data)
    ev, tr = run(panel, cal, taiex, industry, Path(a.out), a.limit, a.jobs)
    man = {"inputs": {"stock_daily.parquet": sha256(data / "stock_daily.parquet"),
                      "adj_factors.parquet": sha256(Path(a.factors))},
           "events": int(len(ev)), "entered": int((ev["entry_status"] == "OK").sum()), "trade_rows": int(len(tr)),
           "limit": a.limit, "industry_unknown_events": int((ev["heat_a_b"] == "UNKNOWN").sum())}
    (Path(a.out) / "build_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    print(json.dumps(man, ensure_ascii=False))


if __name__ == "__main__":
    main()
