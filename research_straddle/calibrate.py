"""校正係數 k:用期交所近 30 個交易日的逐筆成交,比較到期日 09:15 的實際價平雙買價格與推算值。

    推算值(k=1) = Bachelier 雙買(F = 09:15 指數, K = 最近履約價, s = 夜盤收盤反推的 s_night)
    實際值      = 09:13:00–09:17:00 該履約價 Call、Put 的成交量加權均價相加
    k           = 讓推算值等於實際值所需的 s 倍數(各到期日取中位數)

用法:python research_straddle/calibrate.py
輸出:results/calibration.md、results/calibration.json
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.optimize import brentq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data  # noqa: E402
from backtest_straddle import bach_straddle, night_vol  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
TICK_CACHE = HERE / "cache" / "ticks"
LIST_URL = "https://www.taifex.com.tw/cht/3/dlOptPrevious30DaysSalesData"


def tick_urls() -> dict:
    html = requests.get(LIST_URL, headers=data.UA, timeout=60).text
    urls = re.findall(r"https://www\.taifex\.com\.tw/file/taifex/Dailydownload/OptionsDailydownloadCSV/OptionsDaily_(\d{4})_(\d{2})_(\d{2})\.zip", html)
    return {pd.Timestamp(f"{y}-{m}-{d}"): f"https://www.taifex.com.tw/file/taifex/Dailydownload/OptionsDailydownloadCSV/OptionsDaily_{y}_{m}_{d}.zip"
            for y, m, d in urls}


def ticks_for(date: pd.Timestamp, url: str, contract: str) -> pd.DataFrame:
    """只留該到期合約的日盤成交,存成小檔快取。"""
    TICK_CACHE.mkdir(parents=True, exist_ok=True)
    f = TICK_CACHE / f"{date:%Y%m%d}_{contract}.csv"
    if f.exists():
        return pd.read_csv(f, dtype={"t": str})
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / "a.zip"
        z.write_bytes(requests.get(url, headers=data.UA, timeout=300).content)
        rows = []
        with zipfile.ZipFile(z) as zf:
            for name in zf.namelist():
                with zf.open(name) as fh:
                    for raw in fh:
                        line = raw.decode("big5", errors="ignore")
                        if "TXO" not in line or contract not in line:
                            continue
                        p = [x.strip() for x in line.split(",")]
                        if len(p) < 8 or p[1] != "TXO" or p[3] != contract or p[0] != f"{date:%Y%m%d}":
                            continue
                        t = p[5].zfill(6)
                        if not ("084500" <= t <= "134500"):
                            continue
                        rows.append((float(p[2]), p[4], t, float(p[6]), int(p[7])))
    df = pd.DataFrame(rows, columns=["K", "cp", "t", "px", "q"])
    df.to_csv(f, index=False)
    return df


def actual_straddle(tk: pd.DataFrame, K: float, t0="091300", t1="091700"):
    w = tk[(tk["K"] == K) & (tk["t"] >= t0) & (tk["t"] <= t1)]
    out = {}
    for cp in ("C", "P"):
        x = w[w["cp"] == cp]
        if x.empty:
            return np.nan
        out[cp] = (x["px"] * x["q"]).sum() / x["q"].sum()
    return out["C"] + out["P"]


def main():
    urls = tick_urls()
    ex = data.expiries(2026, pd.Timestamp.today().year)
    ex = ex[ex["date"].isin(urls.keys())]
    rows = []
    for r in ex.itertuples():
        print(f"{r.date:%Y-%m-%d} {r.contract}")
        tk = ticks_for(r.date, urls[r.date], r.contract)
        opt = data.option_day(r.date)
        F, s, n = night_vol(opt, r.contract)
        idx = data.index_5s(r.date)
        S = float(idx.get("09:15:00", np.nan))
        strikes = sorted(tk["K"].unique())
        K = min(strikes, key=lambda x: abs(x - S))
        act = actual_straddle(tk, K)
        model1 = bach_straddle(S, K, s)
        try:
            k = brentq(lambda kk: bach_straddle(S, K, kk * s) - act, 0.05, 5)
        except ValueError:
            k = np.nan
        rows.append(dict(date=r.date, contract=r.contract, idx0915=S, K=K, actual=act, model_k1=model1,
                         k=k, s_night=s, n_iv=n))
    df = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "calibration.csv", index=False)
    k_med = float(df["k"].median())
    err = (df.apply(lambda r: bach_straddle(r.idx0915, r.K, k_med * r.s_night), axis=1) / df["actual"] - 1)
    (OUT / "calibration.json").write_text(json.dumps({"k": round(k_med, 3), "n": int(df["k"].notna().sum()),
                                                      "abs_err_median": float(err.abs().median())}))
    L = ["# 進場價校正(09:15 價平雙買:實際成交 vs 推算)\n",
         f"k(中位數)= **{k_med:.3f}**,樣本 {df['k'].notna().sum()} 個到期日;用這個 k 推算,誤差中位數 {err.abs().median() * 100:.1f}%。\n",
         "| 日期 | 合約 | 09:15 指數 | 履約價 | 實際雙買 | 推算(k=1) | 推算(k 中位數) | 誤差 | 該日 k |", "|---|---|---|---|---|---|---|---|---|"]
    for (_, r), e in zip(df.iterrows(), err):
        L.append(f"| {r.date:%m/%d} | {r.contract} | {r.idx0915:,.0f} | {r.K:,.0f} | {r.actual:.0f} | {r.model_k1:.0f} | "
                 f"{bach_straddle(r.idx0915, r.K, k_med * r.s_night):.0f} | {e * 100:+.1f}% | {r.k:.3f} |")
    (OUT / "calibration.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
