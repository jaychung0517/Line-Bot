"""美股大盤研究：原始檔 → 每個指數一張對齊的日資料表，與資料檢查（規格 §4）。

主軸：訊號標的的交易日（SPX 用 ^GSPC，1990 起；NDX 用 QQQ，1999-03 起）。
欄位：date, sig_close, etf_close, etf_adj, l2_adj, l3_adj, rate（3 個月國庫券年利率 %，前值補）。
ETF 上市前為 NaN。訊號收盤若出現 ±40% 以上單日變動（疑似未還原分割），改用該標的 Adj_Close，並記在 attrs。
"""
import numpy as np
import pandas as pd

INDEX = {"SPX": {"sig": "^GSPC", "etf": "SPY", "l2": "SSO", "l3": "UPRO"},
         "NDX": {"sig": "QQQ", "etf": "QQQ", "l2": "QLD", "l3": "TQQQ"}}
SPLIT_JUMP = 0.40
BIG_MOVE = 0.25


def build(raw: dict, key: str) -> pd.DataFrame:
    m = INDEX[key]
    sig = raw[m["sig"]]
    uses_adj = bool((sig["close"].pct_change().abs() >= SPLIT_JUMP).any())
    df = pd.DataFrame({"date": sig["date"], "sig_close": (sig["adj"] if uses_adj else sig["close"]).to_numpy()})
    etf = raw[m["etf"]].rename(columns={"close": "etf_close", "adj": "etf_adj"})
    df = df.merge(etf, on="date", how="left")
    for k in ("l2", "l3"):
        df = df.merge(raw[m[k]][["date", "adj"]].rename(columns={"adj": f"{k}_adj"}), on="date", how="left")
    rate = raw["DTB3"].dropna().assign(t=lambda x: pd.to_datetime(x["date"])).sort_values("t")
    df = df.assign(t=pd.to_datetime(df["date"])).sort_values("t")
    df = pd.merge_asof(df, rate[["t", "rate"]], on="t", direction="backward").drop(columns="t")
    df["rate"] = df["rate"].ffill()
    df = df.reset_index(drop=True)
    df.attrs["sig_uses_adj"] = uses_adj
    return df


def qa(df: pd.DataFrame) -> dict:
    moves = []
    for col in ("sig_close", "etf_adj", "l2_adj", "l3_adj"):
        r = df[col].pct_change(fill_method=None)
        for i in np.flatnonzero((r.abs() >= BIG_MOVE).to_numpy()):
            moves.append((df["date"].iloc[i], col, round(float(r.iloc[i]) * 100, 2)))
    div = (df["etf_adj"].pct_change(fill_method=None) - df["etf_close"].pct_change(fill_method=None))
    dy = div.groupby(df["date"].str[:4]).sum() * 100
    return {"dup_dates": int(df["date"].duplicated().sum()), "missing_sig": int(df["sig_close"].isna().sum()),
            "big_moves": moves, "div_yield_by_year": dy[df.groupby(df["date"].str[:4])["etf_adj"].count() > 0]
            .round(2).to_dict(), "sig_uses_adj": bool(df.attrs.get("sig_uses_adj", False)),
            "rate_missing": int(df["rate"].isna().sum())}
