"""老余破底翻（標準／ICT／互換）十年回測：偵測與出場都直接呼叫上線程式，規則與影子追蹤完全相同。

偵測：laoyu_shadow.detect_laoyu（對每天的 df.iloc[:t+1] 呼叫，最近 300 根，無未來函數），用官方還原係數的還原價。
出場：research_v2.shadow.laoyu_track.simulate（停損＝下紅圈；一比一先賣一半、隔天起停損移到成本；剩下一半 8 種出場）。
股票池：普通股；訊號日前一天成交量 ≥ 200 張（同主程式股票池預篩）。成本：主（手續費 2.8 折＋證交稅）、保守（全額＋一檔滑價）。
輸出（逐筆資料含授權衍生資料，不提交）：--out 目錄的 signals.parquet、trades.parquet；報告另由 laoyu_bt_report 產生。
用法：python -m research_v2.laoyu_bt --data V2_ARTIFACT_DIR --out DIR [--workers 4] [--limit N]
"""
import argparse
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import _atr, detect_laoyu, pause_type
from research_v2.mainline.events import load_panel
from research_v2.mainline.exits import COST_CONS, COST_MAIN, LIMIT, net_pct
from research_v2.mainline.features import pit_adjusted
from research_v2.qa_rules import tick_of
from research_v2.shadow.laoyu_track import VARIANTS, simulate

WINDOW = 300
MIN_PREV_VOL = 200_000
KEEP = ["pattern", "signal_date", "entry", "stop", "target_1to1", "one_r", "rr", "right_high", "break_low", "pause_type",
        "retrace", "retrace_band", "retrace_close", "fierce_break", "has_surge", "surge", "pos52", "above_ema21",
        "ema21_slope10", "is_red", "close_pos", "break_depth_atr", "zone_enter_date", "break_low_date", "right_high_date",
        "blue_high", "blue_close_break", "yellow_vs_blue"]


def scan_code(args):
    code, g = args
    g = g.reset_index(drop=True)
    ok = g[["a_open", "a_high", "a_low", "a_close"]].notna().all(axis=1) & (g["volume"] > 0)
    d = g[ok].reset_index(drop=True)
    if len(d) < 140:
        return []
    df = pd.DataFrame({"Open": d["a_open"].to_numpy(), "High": d["a_high"].to_numpy(), "Low": d["a_low"].to_numpy(),
                       "Close": d["a_close"].to_numpy(), "Volume": d["volume"].to_numpy(float)},
                      index=pd.DatetimeIndex(d["date"]))
    o, h, l, c, v = (df[k].to_numpy() for k in ("Open", "High", "Low", "Close", "Volume"))
    a = _atr(h, l, c, 14)
    out = []
    for t in range(130, len(df)):
        if v[t - 1] < MIN_PREV_VOL or h[t] >= h[max(0, t - 15):t].max():
            continue                                   # 股票池預篩；今天創 15 日新高不可能是黃圈
        if pause_type(o, h, l, c, t, a[t]) is None:
            continue                                   # 必要條件：今天是停頓K（只為加速，結果相同）
        for r in detect_laoyu(df.iloc[max(0, t - WINDOW + 1):t + 1]):
            rec = {k: r.get(k) for k in KEEP}
            rec.update(code=code, vol5=float(v[max(0, t - 5):t].mean()), raw_close=float(d.at[t, "close"]))
            out.append(rec)
    return out


def sim_code(args):
    code, g, sigs = args
    g = g.reset_index(drop=True)
    dates = g["date"].to_numpy()
    O, H, L, C = (g["a_" + k].to_numpy(float) for k in ("open", "high", "low", "close"))
    A = _atr(H, L, C, 14)
    ema = {n: g[f"ema{n}"].to_numpy(float) for n in (5, 10, 20)}
    pos = {d: i for i, d in enumerate(dates)}
    rows = []
    for s in sigs:
        i = pos[s["signal_date"]]
        mult = C[i] / g.at[i, "close"] if g.at[i, "close"] else 1.0
        for mode in ("close", "open"):
            row = {"code": code, "pattern": s["pattern"], "signal_date": s["signal_date"], "entry_mode": mode}
            if mode == "open" and i + 1 < len(O) and np.isfinite(O[i + 1]) and O[i + 1] / C[i] - 1 >= LIMIT:
                row["phase"] = "LIMIT_UP"; rows.append(row); continue
            entry = s["entry"] if mode == "close" else (O[i + 1] if i + 1 < len(O) else np.nan)
            res = simulate(O, H, L, C, A, ema, i, entry, s["stop"], s["target_1to1"], s["one_r"], mode)
            row["phase"] = res["phase"]
            row["target_date"] = dates[res["target_j"]] if res["target_j"] is not None else None
            if res["variants"]:
                tick = float(tick_of(np.array([entry / mult]))[0]) * mult
                row["entry_price"] = float(entry)
                for v, (st, sells, j, why) in res["variants"].items():
                    row[f"st_{v}"] = st
                    row[f"ret_{v}"] = net_pct(entry, sells, COST_CONS, tick)
                    row[f"retm_{v}"] = net_pct(entry, sells, COST_MAIN, tick)
                    row[f"days_{v}"] = int(j - i)
                    row[f"exit_{v}"] = dates[j]
                    row[f"why_{v}"] = why
            rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    panel, calendar = load_panel(Path(a.data), Path(a.factors))
    px = pit_adjusted(panel)
    cols = ["code", "date", "open", "high", "low", "close", "volume", "a_open", "a_high", "a_low", "a_close",
            "ema5", "ema10", "ema20"]
    groups = [(c, g[cols]) for c, g in px[cols].groupby("code", sort=True)]
    if a.limit:
        groups = groups[:a.limit]
    print(f"載入 {len(groups)} 檔，{time.time() - t0:.0f} 秒", flush=True)
    with Pool(a.workers) as pool:
        sig = [r for rs in pool.imap_unordered(scan_code, groups, chunksize=4) for r in rs]
    sig = pd.DataFrame(sig)
    print(f"訊號 {len(sig)} 筆，{time.time() - t0:.0f} 秒", flush=True)
    sig.to_parquet(out / "signals.parquet", index=False)
    by = {c: g.to_dict("records") for c, g in sig.groupby("code")} if len(sig) else {}
    jobs = [(c, g, by[c]) for c, g in groups if c in by]
    with Pool(a.workers) as pool:
        tr = [r for rs in pool.imap_unordered(sim_code, jobs, chunksize=4) for r in rs]
    tr = pd.DataFrame(tr)
    tr.to_parquet(out / "trades.parquet", index=False)
    ew = ew_index_frame(px)
    ew.to_parquet(out / "ew_index.parquet", index=False)
    print(f"完成：交易 {len(tr)} 列，{time.time() - t0:.0f} 秒", flush=True)


def ew_index_frame(px: pd.DataFrame) -> pd.DataFrame:
    """同期等權全市場（每日個股還原報酬的平均，累乘）；判斷賺的是選股還是大盤。"""
    from research_v2.mainline.report_r2 import ew_index
    return ew_index(px)


if __name__ == "__main__":
    main()
