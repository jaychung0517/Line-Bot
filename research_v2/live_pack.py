"""產生訓練 App「即時繪圖」用的案例包（不含任何 PNG）。

輸出一個 ZIP：
  cases.json      ：每題的匿名 chart_id、代碼、T、結構停損與 2R 結果、八模式結果
  windows.parquet ：每題 T−80～T+40 的正規化 OHLC（T 收盤 = 100，依官方除權息還原）、
                    EMA5/10/20/23/60、成交量（百萬股）與量均線，float32
  manifest.json   ：版本、案例數、cases.json 的 SHA256（作為 App 的 dataset_sha）

用法
  python -m research_v2.live_pack --data V2DATA --labels labels_all.parquet --out live_pack.zip --n 200
"""
import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.gallery import load_prices
from research_v2.labels import MODES, POST

PRE, WARM = 80, 130
FORMAT = "KLINE_LIVE_PACK_V1"
# 題庫系列：App 以此作為 dataset_sha（收藏、輪次的鍵）。同一系列擴充或重建時保持不變，
# chart_id 由 (代碼, T) 決定，因此舊收藏在新案例包中仍對得上。
SERIES = "success-reach-2R-v1"


def chart_id(code, t):
    return "CH_" + str(int(hashlib.sha256(f"v2live|{code}|{t}".encode()).hexdigest(), 16) % 10**8).zfill(8)


def chart_id_alt(code, t):
    """8 位數題號約 1 萬題就可能碰撞；碰撞時（依代碼、T 排序的後者）改用 10 位數備用題號。"""
    return "CH_" + str(int(hashlib.sha256(f"v2live|{code}|{t}|alt".encode()).hexdigest(), 16) % 10**10).zfill(10)


def assign_ids(pairs):
    """pairs：(code, T) 清單 → {(code, T): chart_id}，保證不重複且與排序無關的部分盡量沿用 8 位題號。"""
    out, used = {}, set()
    for code, t in sorted(set(pairs)):
        cid = chart_id(code, t)
        if cid in used:
            cid = chart_id_alt(code, t)
        if cid in used:
            raise ValueError(f"題號碰撞無法解決：{code} {t}")
        used.add(cid)
        out[(code, t)] = cid
    return out


def isolate(df, px_idx, gap=20):
    """同股成功事件至少相隔 gap 個交易日（依時間先後保留）。"""
    keep, last = [], {}
    for r in df.sort_values(["code", "T"]).itertuples():
        i = px_idx[(r.code, r.T)]
        if r.code in last and i - last[r.code] < gap:
            continue
        last[r.code] = i
        keep.append(r.Index)
    return df.loc[keep]


def build(px, labels, n, seed=20261201):
    px = px.sort_values(["code", "date"]).reset_index(drop=True)
    idx = {k: i for i, k in enumerate(zip(px["code"], px["date"]))}
    succ = labels[(labels["status"] == "OK") & (labels["success_2R"] == True)].copy()  # noqa: E712
    succ = isolate(succ, idx)
    succ_all = succ  # 題號依「全部成功案例」分配，抽樣子集與完整題庫的題號一致
    if n and n < len(succ):
        # 依年度等比例抽樣，避免集中在某幾年
        succ["year"] = succ["T"].str[:4]
        frac = n / len(succ)
        succ = (succ.groupby("year", group_keys=False)
                .apply(lambda g: g.sample(max(1, round(len(g) * frac)), random_state=seed)))
        succ = succ.sample(min(n, len(succ)), random_state=seed)
    raw = {k: px[k].to_numpy(float) for k in ("open", "high", "low", "close")}
    vol = px["volume"].to_numpy(float)
    cum = pd.Series(np.log(px["factor"].to_numpy(float))).groupby(px["code"].to_numpy()).cumsum().to_numpy()
    cases, frames = [], []
    ids = assign_ids(zip(succ_all["code"], succ_all["T"]))
    for r in succ.sort_values("T").itertuples():
        i = idx[(r.code, r.T)]
        s, e = i - WARM, i + POST + 1
        scale = np.exp(cum[i + 1] - cum[s:e])
        p = {k: raw[k][s:e] * scale for k in raw}
        base = p["close"][WARM] / 100.0
        w = {k: p[k] / base for k in p}
        c = pd.Series(w["close"])
        for m in (5, 10, 20, 23, 60):
            w[f"ema{m}"] = c.ewm(span=m, adjust=False).mean().to_numpy()
        v = pd.Series(vol[s:e] / 1e6)
        w["vol_m"] = v.to_numpy()
        for m in (5, 20):
            w[f"vma{m}"] = v.rolling(m, min_periods=1).mean().to_numpy()
        df = pd.DataFrame({k: np.asarray(val[WARM - PRE:], dtype="float32") for k, val in w.items()})
        cid = ids[(r.code, r.T)]
        df.insert(0, "x", np.arange(-PRE, POST + 1, dtype="int16"))
        df.insert(0, "chart_id", cid)
        frames.append(df)
        modes = [{"mode": m, "status": getattr(r, f"{m}_status"),
                  "R": None if pd.isna(getattr(r, f"{m}_R")) else round(float(getattr(r, f"{m}_R")), 4),
                  "exit": getattr(r, f"{m}_exit")} for m in MODES]
        cases.append({
            "chart_id": cid, "code": r.code, "T": r.T, "case_class": "success", "split": "TRAIN",
            "market_group": "SUCCESS_REACH_2R_V2", "ratio": round(r.ratio, 3),
            "entry": r.entry, "initial_stop": r.initial_stop, "anchor_type": r.anchor_type,
            "entry_n": round(r.entry / base, 4), "stop_n": round(r.initial_stop / base, 4),
            "R0_pct": round(r.R0_pct, 3), "R0_atr": round(r.R0_atr, 3), "days_to_2R": int(r.days_to_2R),
            "reachable_max_R": round(r.reachable_max_R, 3), "raw_max_R40": round(r.raw_max_R40, 3),
            "ret_T5": round(r.ret_T5, 2), "ret_T10": round(r.ret_T10, 2), "ret_T20": round(r.ret_T20, 2),
            "ret_T40": round(r.ret_T40, 2),
            "median_net_R_8mode": None if pd.isna(r.median_net_R_8mode) else round(float(r.median_net_R_8mode), 4),
            "modes": modes,
            "research_status": "EXPLORATORY_ONLY_V2_EXCLUSION_QA",
        })
    return cases, pd.concat(frames, ignore_index=True)


def write_pack(cases, windows, out: Path, note=""):
    cj = json.dumps({"format": FORMAT, "cases": cases}, ensure_ascii=False, separators=(",", ":")).encode()
    buf = io.BytesIO()
    windows.to_parquet(buf, index=False, compression="zstd")
    wb = buf.getvalue()
    manifest = {"format": FORMAT, "series": SERIES,
                "series_sha256": hashlib.sha256(f"KLINE_LIVE_SERIES|{SERIES}".encode()).hexdigest(),
                "case_count": len(cases), "cases_sha256": hashlib.sha256(cj).hexdigest(),
                "windows_sha256": hashlib.sha256(wb).hexdigest(), "note": note}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        z.writestr("cases.json", cj)
        z.writestr("windows.parquet", wb)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--split-by-year", action="store_true",
                    help="依 T 年份拆成多個案例包（Supabase 免費方案單檔上限 50MB）；--out 為輸出資料夾")
    a = ap.parse_args()
    px = load_prices(Path(a.data), Path(a.factors))
    cases, windows = build(px, pd.read_parquet(a.labels), a.n)
    if not a.split_by_year:
        m = write_pack(cases, windows, Path(a.out), note=f"n={a.n}")
        print(json.dumps(m, ensure_ascii=False), Path(a.out).stat().st_size // 1024, "KB")
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    years = sorted({c["T"][:4] for c in cases})
    for y in years:
        part = [c for c in cases if c["T"].startswith(y)]
        ids = {c["chart_id"] for c in part}
        f = out / f"{SERIES}_{y}.zip"
        m = write_pack(part, windows[windows["chart_id"].isin(ids)], f, note=f"year={y}")
        print(f.name, m["case_count"], "cases", f.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
