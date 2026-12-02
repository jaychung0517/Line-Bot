"""台股大盤研究：由原始檔建立乾淨的日序列並做資料驗收（規格 docs/superpowers/specs/2026-12-02-index-research-design.md）。

輸出欄位（每個交易日一列）
  taiex_open/high/low/close   加權價格指數
  tr                          加權股價報酬指數（含息，2003 起）
  etf50, etf50_adj            0050 原始收盤、含息還原（配息與 2025-06-18 1 拆 4 都還原）
  l2, l2_adj                  00631L 原始收盤、還原（偵測到的分割還原）
  tx_front, tx_cont           台指期近月收盤（一般交易時段）、換月連續報酬序列
驗收：日期重複、非正值、OHLC 次序、單日漲跌超限、與官方表抽樣比對（另見 official_check）。
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd


def _load(raw: Path, name: str) -> pd.DataFrame:
    return pd.DataFrame(json.loads((raw / name).read_text())["data"])


def taiex(raw: Path) -> pd.DataFrame:
    t = _load(raw, "TaiwanStockPrice_TAIEX.json")
    t = t[t["close"] > 0].drop_duplicates("date").sort_values("date")
    return t.rename(columns={"open": "taiex_open", "max": "taiex_high", "min": "taiex_low", "close": "taiex_close"})[
        ["date", "taiex_open", "taiex_high", "taiex_low", "taiex_close"]]


def total_return(raw: Path) -> pd.DataFrame:
    t = _load(raw, "TaiwanStockTotalReturnIndex_TAIEX.json")
    t = t[t["price"] > 0].drop_duplicates("date").sort_values("date")
    return t.rename(columns={"price": "tr"})[["date", "tr"]]


def adjusted_etf(px: pd.DataFrame, div: pd.DataFrame | None, index_ret: pd.Series | None = None,
                 lever: float = 1.0) -> pd.DataFrame:
    """回傳 date, raw, adj, factor, event。
    配息：factor = after_price ÷ before_price（除息日）。
    分割：除息以外、單日價格比 < 0.5 或 > 2 的日子視為分割；比例 = 當日價 ÷ 前日價 ÷ (1 + lever × 指數當日報酬)，
          四捨五入到最接近的 1/k（k = 1～50）。"""
    p = px[px["close"] > 0].drop_duplicates("date").sort_values("date").reset_index(drop=True)
    f = pd.Series(1.0, index=p.index)
    ev = pd.Series("", index=p.index)
    if div is not None and len(div):
        dmap = {r.date: r.after_price / r.before_price for r in div.itertuples() if r.before_price > 0}
        for i, d in enumerate(p["date"]):
            if d in dmap:
                f[i] *= dmap[d]
                ev[i] = "dividend"
    ratio = p["close"] / p["close"].shift()
    for i in np.flatnonzero(((ratio < 0.5) | (ratio > 2)).to_numpy()):
        r = ratio.iloc[i]
        if index_ret is not None:
            ir = index_ret.get(p.at[i, "date"], 0.0)
            r = r / (1 + lever * (ir if np.isfinite(ir) else 0.0))
        k = int(round(1 / r)) if r < 1 else 1
        f[i] *= (1 / k) if r < 1 else round(r)
        ev[i] = f"split_1_to_{k}" if r < 1 else f"reverse_{round(r)}"
    cum = np.cumprod(f.to_numpy()[::-1])[::-1]
    mult = np.append(cum[1:], 1.0)
    return pd.DataFrame({"date": p["date"], "raw": p["close"], "adj": p["close"] * mult, "factor": f, "event": ev})


def futures_front(raw: Path) -> pd.DataFrame:
    """一般交易時段、月份契約（排除跨月價差與週契約），每日取最近月；換月日以新近月自身前一日收盤計算報酬。"""
    x = _load(raw, "TaiwanFuturesDaily_TX.json")
    x = x[(x["trading_session"] == "position") & x["contract_date"].str.fullmatch(r"\d{6}") & (x["close"] > 0)
          & (x["volume"] > 0)]
    x = x.sort_values(["date", "contract_date"])
    front = x.groupby("date").first().reset_index()[["date", "contract_date", "close", "settlement_price"]]
    prev = x.set_index(["date", "contract_date"])["close"]
    dates = front["date"].tolist()
    rets = [np.nan]
    for k in range(1, len(front)):
        c = front.at[k, "contract_date"]
        p = prev.get((dates[k - 1], c))
        rets.append(front.at[k, "close"] / p - 1 if p and p > 0 else np.nan)
    front["ret"] = rets
    front["tx_cont"] = 100 * np.cumprod(1 + front["ret"].fillna(0).to_numpy())
    return front.rename(columns={"close": "tx_front", "contract_date": "tx_contract"})


def build(raw: Path) -> tuple[pd.DataFrame, dict]:
    t = taiex(raw)
    ir = t.set_index("date")["taiex_close"].pct_change()
    e50 = adjusted_etf(_load(raw, "TaiwanStockPrice_0050.json"), _load(raw, "TaiwanStockDividendResult_0050.json"), ir, 1)
    l2 = adjusted_etf(_load(raw, "TaiwanStockPrice_00631L.json"), None, ir, 2)
    fx = futures_front(raw)
    df = t.merge(total_return(raw), on="date", how="left")
    df = df.merge(e50.rename(columns={"raw": "etf50", "adj": "etf50_adj", "factor": "f50", "event": "ev50"}), on="date", how="left")
    df = df.merge(l2.rename(columns={"raw": "l2", "adj": "l2_adj", "factor": "fl2", "event": "evl2"}), on="date", how="left")
    df = df.merge(fx[["date", "tx_contract", "tx_front", "tx_cont"]], on="date", how="left")
    qa = qa_checks(df, e50, l2, fx)
    return df, qa


def qa_checks(df, e50, l2, fx) -> dict:
    q = {}
    o, h, lo, c = (df[k] for k in ("taiex_open", "taiex_high", "taiex_low", "taiex_close"))
    q["taiex_rows"] = int(len(df))
    q["taiex_range"] = (df["date"].min(), df["date"].max())
    q["taiex_dup_dates"] = int(df["date"].duplicated().sum())
    q["taiex_ohlc_bad"] = int(((h < np.maximum(o, c) - 1e-6) | (lo > np.minimum(o, c) + 1e-6) | (o <= 0)).sum())
    r = c.pct_change()
    limit = np.where(df["date"] < "2015-06-01", 0.071, 0.101)
    q["taiex_limit_breaches"] = df.loc[r.abs() > limit, "date"].tolist()
    q["tr_missing_after_2003"] = int(df.loc[df["date"] >= "2003-01-02", "tr"].isna().sum())
    yr = df.assign(y=df["date"].str[:4]).groupby("y").agg(p0=("taiex_close", "first"), p1=("taiex_close", "last"),
                                                          t0=("tr", "first"), t1=("tr", "last"))
    yr["div_yield_pct"] = ((yr.t1 / yr.t0) / (yr.p1 / yr.p0) - 1) * 100
    q["tr_minus_price_by_year"] = yr["div_yield_pct"].round(2).dropna().to_dict()
    q["etf50_events"] = e50.loc[e50["event"] != "", ["date", "event", "factor"]].values.tolist()
    q["l2_events"] = l2.loc[l2["event"] != "", ["date", "event", "factor"]].values.tolist()
    # 0050 含息 vs 報酬指數：逐年報酬差（追蹤誤差＋費用）
    m = df.dropna(subset=["etf50_adj", "tr"]).assign(y=lambda d: d["date"].str[:4])
    g = m.groupby("y").agg(a0=("etf50_adj", "first"), a1=("etf50_adj", "last"), t0=("tr", "first"), t1=("tr", "last"))
    q["etf50_minus_tr_by_year"] = (((g.a1 / g.a0) - (g.t1 / g.t0)) * 100).round(2).to_dict()
    # 00631L 日報酬對 2 × 指數日報酬
    m2 = df.dropna(subset=["l2_adj"])
    lr, ixr = m2["l2_adj"].pct_change(), m2["taiex_close"].pct_change()
    ok = lr.notna() & ixr.notna()
    q["l2_beta_vs_taiex"] = float(np.polyfit(ixr[ok], lr[ok], 1)[0])
    q["l2_daily_tracking_sd_pct"] = float((lr[ok] - 2 * ixr[ok]).std() * 100)
    # 台指期
    q["tx_rows"] = int(fx["tx_front"].notna().sum())
    q["tx_range"] = (fx["date"].min(), fx["date"].max())
    q["tx_ret_missing"] = int(fx["ret"].isna().sum())
    q["tx_basis_pct_median"] = float(((df["tx_front"] / df["taiex_close"] - 1) * 100).median())
    q["tx_extreme_days"] = fx.loc[fx["ret"].abs() > 0.105, "date"].tolist()
    return q
