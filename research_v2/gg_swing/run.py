"""GG 波段回測主程式：訊號 → 逐筆交易（3 組別 × 2 進場 × 6 出場）→ 資金模擬（F／D）。

用法
  python -m research_v2.gg_swing.run --data V2_ARTIFACT_DIR --inst FVB_PANEL/inst.parquet \
      --out DIR [--workers 4] [--limit N]
  --inst 未提供時必須加 --no-chip（籌碼一律 0 分，只供除錯，不可當正式結果）。
輸出（逐筆含授權衍生資料，不提交）：signals.parquet、trades.parquet、ew_index.parquet、nav.parquet、
  portfolio_trades.parquet、portfolio_summary.json、run_meta.json。
"""
from __future__ import annotations

import argparse
import json
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.gg_swing import lists as LS
from research_v2.gg_swing import portfolio as PF
from research_v2.gg_swing import signals as S
from research_v2.gg_swing import trades as T

COLS = ["code", "date", "open", "high", "low", "close", "volume", "money", "a_open", "a_high", "a_low", "a_close"]
IS_END = "2021-12-31"
# 交易組別：v1 原版、v2 修正版、v2s 修正版＋停損變體（結構停損距離 > 8% 時改用訊號日最低價，仍須 ≤ 8%）
VARIANTS = {"v1": ("v1",), "v2": ("v2", "v2s")}


def valid_rows(g: pd.DataFrame) -> pd.DataFrame:
    ok = g[["a_open", "a_high", "a_low", "a_close"]].notna().all(axis=1) & (g["volume"] > 0) & (g["close"] > 0)
    return g[ok].sort_values("date").reset_index(drop=True)


def process_code(job) -> tuple[list, list]:
    code, d, rs_by_ver, market, chip, disp, attn = job
    dates = d["date"].to_numpy()
    O, H, L, C = (d["a_" + k].to_numpy(float) for k in ("open", "high", "low", "close"))
    ema = {n: S.ema(C, n) for n in (9, 10, 21)}
    sigs, rows = [], []
    for ver in S.VERSIONS:
        for s in S.scan_code(code, d, ver, rs_by_ver[ver], market, chip):
            i = int(np.searchsorted(dates, s["date"]))
            e_date = dates[i + 1] if i + 1 < len(dates) else None
            s["attention"] = s["date"] in attn
            s["disposal"] = LS.in_disposal(disp, code, s["date"]) or (e_date is not None and
                                                                      LS.in_disposal(disp, code, e_date))
            sigs.append(s)
            if s["disposal"]:
                continue
            for variant, mode in [(v, m) for v in VARIANTS[ver] for m in T.ENTRY_MODES]:
                base = {"code": code, "signal_date": s["date"], "version": ver, "variant": variant,
                        "entry_mode": mode}
                st, px = T.fill_entry(O, H, L, C, i, mode)
                if st != "OK":
                    rows.append({**base, "status": st})
                    continue
                stop, R, note = T.plan_stop(px, s["stop_ref"])
                if stop is None and variant == "v2s":          # 停損變體：結構停損太遠改用訊號日最低價
                    stop, R, note = T.plan_stop(px, s["low"])
                    if stop is not None:
                        note = "STOP_SIGNAL_LOW" + (f"+{note}" if note else "")
                if stop is None:
                    rows.append({**base, "status": note, "entry_price": px})
                    continue
                for x in T.EXITS:
                    res = T.simulate(O, H, L, C, ema, i, px, stop, R, s["pivot"], x)
                    f = res["fills"]
                    ret_s, r_s = T.net_result(px, f, R, T.COST_SPEC)
                    ret_m, r_m = T.net_result(px, f, R, T.COST_MAIN)
                    hj = res["hit2r_j"]
                    rows.append({**base, "exit_id": x, "status": res["status"], "entry_date": dates[i + 1],
                                 "entry_price": px, "stop": stop, "stop_note": note, "R": R,
                                 "exit_date": dates[res["last_j"]], "days": int(res["last_j"] - i),
                                 "exit_reason": f[-1][3], "be_date": dates[hj + 1] if hj is not None and
                                 hj + 1 < len(dates) else None,
                                 "net_ret": ret_s, "net_R": r_s, "net_ret_main": ret_m, "net_R_main": r_m,
                                 "fills": json.dumps([(str(dates[j]), fr, p, w) for j, fr, p, w in f])})
    return sigs, rows


def build_jobs(px: pd.DataFrame, market: dict, chip: pd.DataFrame | None, disp: dict, attn: pd.DataFrame | None,
               limit: int = 0):
    groups = [(c, valid_rows(g)) for c, g in px[COLS].groupby("code", sort=True)]
    groups = [(c, g) for c, g in groups if len(g) > 130]
    if limit:
        groups = groups[:limit]
    rs = {}
    for ver, col in (("v1", "close"), ("v2", "a_close")):
        t = S.rs_table({c: (g["date"].to_numpy(), g[col].to_numpy(float)) for c, g in groups})
        rs[ver] = {c: dict(zip(x["date"], x["rs_pct"])) for c, x in t.groupby("code")}
    chip_by = {} if chip is None else {c: set(x.loc[x["chip"], "date"]) for c, x in chip.groupby("code")}
    attn_by = {} if attn is None else {c: set(x["date"]) for c, x in attn.groupby("code")}
    return [(c, g, {v: rs[v].get(c, {}) for v in rs}, market, chip_by.get(c, set()), disp, attn_by.get(c, set()))
            for c, g in groups], groups


def portfolio_inputs(tr: pd.DataFrame, sig: pd.DataFrame, industry: pd.DataFrame) -> pd.DataFrame:
    keep = ["code", "date", "version", "score", "grade", "rs_pct", "market_up"]
    t = tr[tr["exit_id"].notna()].merge(sig[keep].rename(columns={"date": "signal_date"}),
                                         on=["code", "signal_date", "version"], how="left")
    ind = dict(zip(industry["code"], industry["industry"]))
    t["industry"] = [ind.get(c) or f"未分類-{c}" for c in t["code"]]
    t["fills"] = [[tuple(x) for x in json.loads(f)] for f in t["fills"]]
    return t


def run_portfolios(tp: pd.DataFrame, close_wide: pd.DataFrame):
    navs, trades, summary = [], [], {}
    for (ver, mode, x), g in tp.groupby(["variant", "entry_mode", "exit_id"]):
        for tiers in (False, True):
            key = f"{ver}_{mode}_{x}_{'D' if tiers else 'F'}"
            nav, done, skips = PF.simulate(g, close_wide, PF.PortfolioRules(tiers=tiers))
            nav["combo"] = key
            done["combo"] = key
            navs.append(nav)
            trades.append(done)
            m = {"all": PF.metrics(nav)}
            for name, part in (("is", nav[nav["date"] <= IS_END]), ("oos", nav[nav["date"] > IS_END])):
                if len(part) > 20:
                    m[name] = PF.metrics(part)
            m["skips"] = skips
            m["n_trades"] = int(len(done))
            summary[key] = m
            print(key, f"CAGR {m['all']['cagr']:+.1%} MDD {m['all']['mdd']:.1%} 筆數 {len(done)}", flush=True)
    return pd.concat(navs), pd.concat(trades), summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--inst")
    ap.add_argument("--no-chip", action="store_true")
    ap.add_argument("--lists", default="research_v2/data/gg_swing_lists", help="disposal.csv、attention.csv 所在目錄")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if not a.inst and not a.no_chip:
        ap.error("正式回測需要 --inst（三大法人）；除錯才用 --no-chip")
    from research_v2.mainline.events import load_industry, load_panel, load_taiex
    from research_v2.mainline.features import pit_adjusted
    from research_v2.mainline.report_r2 import ew_index

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    data = Path(a.data)
    panel, _ = load_panel(data, Path(a.factors))
    px = pit_adjusted(panel)
    industry = load_industry(data / "supplementary" / "finmind_TaiwanStockInfo.json")
    mk = S.market_table(load_taiex(data))
    market = {d: (u, t) for d, u, t in mk.itertuples(index=False)}
    chip = None
    if a.inst:
        inst = pd.read_parquet(a.inst, columns=["date", "stock_id", "name", "buy", "sell"])
        inst = inst[(inst["date"] >= "2015-06-01") & inst["name"].isin(["Foreign_Investor", "Investment_Trust"])]
        chip = S.chip_table(inst)
    disp, attn = {}, None
    if a.lists:
        disp = LS.disposal_days(pd.read_csv(Path(a.lists) / "disposal.csv", dtype=str))
        attn = pd.read_csv(Path(a.lists) / "attention.csv", dtype=str)
    jobs, groups = build_jobs(px, market, chip, disp, attn, a.limit)
    print(f"載入 {len(jobs)} 檔，{time.time() - t0:.0f} 秒", flush=True)
    sigs, rows = [], []
    with Pool(a.workers) as pool:
        for s, r in pool.imap_unordered(process_code, jobs, chunksize=4):
            sigs += s
            rows += r
    sig, tr = pd.DataFrame(sigs), pd.DataFrame(rows)
    sig.to_parquet(out / "signals.parquet", index=False)
    tr.to_parquet(out / "trades.parquet", index=False)
    print(f"訊號 {len(sig)}、交易列 {len(tr)}，{time.time() - t0:.0f} 秒", flush=True)
    ok = pd.concat([g for _, g in groups])
    ew_index(ok).to_parquet(out / "ew_index.parquet", index=False)
    close_wide = ok.pivot(index="date", columns="code", values="a_close").sort_index().ffill()
    tp = portfolio_inputs(tr, sig, industry)
    nav, ptr, summary = run_portfolios(tp, close_wide)
    nav.to_parquet(out / "nav.parquet", index=False)
    ptr.to_parquet(out / "portfolio_trades.parquet", index=False)
    (out / "portfolio_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=float))
    meta = {"chip": bool(a.inst), "lists": bool(a.lists), "codes": len(jobs), "signals": int(len(sig)),
            "seconds": round(time.time() - t0), "data_last": str(px["date"].max())}
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print("完成", meta, flush=True)


if __name__ == "__main__":
    main()
