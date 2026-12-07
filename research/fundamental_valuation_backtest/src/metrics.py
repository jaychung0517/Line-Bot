"""績效指標（第 10、11 節）。"""
from __future__ import annotations

import numpy as np
import pandas as pd


def cagr(nav: pd.Series) -> float:
    nav = nav.dropna()
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return (nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 else np.nan


def max_drawdown(nav: pd.Series) -> dict:
    nav = nav.dropna()
    peak = nav.cummax()
    dd = nav / peak - 1
    trough = dd.idxmin()
    pk = nav[:trough].idxmax()
    rec = nav[trough:][nav[trough:] >= nav[pk]]
    rec_date = rec.index[0] if len(rec) else pd.NaT
    # 最長水下期間
    under = dd < 0
    grp = (~under).cumsum()
    longest = int(under.groupby(grp).sum().max()) if under.any() else 0
    return dict(mdd=float(dd.min()), peak=pk, trough=trough, recovery=rec_date,
                recovery_days=(rec_date - trough).days if pd.notna(rec_date) else np.nan,
                longest_underwater_days=longest)


def monthly_returns(nav: pd.Series) -> pd.Series:
    return nav.resample("ME").last().pct_change().dropna()


def info_ratio(nav: pd.Series, bench: pd.Series) -> float:
    a = (monthly_returns(nav) - monthly_returns(bench)).dropna()
    return float(a.mean() * 12 / (a.std() * np.sqrt(12))) if len(a) > 2 and a.std() > 0 else np.nan


def yearly(nav: pd.Series) -> pd.Series:
    y = nav.resample("YE").last()
    first = nav.iloc[0]
    r = y.pct_change()
    r.iloc[0] = y.iloc[0] / first - 1
    r.index = r.index.year
    return r


def sub(nav: pd.Series, a: str, b: str) -> pd.Series:
    return nav[(nav.index >= pd.Timestamp(a)) & (nav.index <= pd.Timestamp(b))]


def summary(nav: pd.Series, bench: pd.Series, subperiods=()) -> dict:
    nav, bench = nav.dropna(), bench.reindex(nav.index).ffill()
    md, mb = max_drawdown(nav), max_drawdown(bench)
    out = dict(cagr=cagr(nav), bench_cagr=cagr(bench), excess=cagr(nav) - cagr(bench),
               vol=float(nav.pct_change().std() * np.sqrt(252)), mdd=md["mdd"], bench_mdd=mb["mdd"],
               mdd_ratio=md["mdd"] / mb["mdd"] if mb["mdd"] else np.nan, recovery_days=md["recovery_days"],
               longest_underwater_days=md["longest_underwater_days"], ir=info_ratio(nav, bench))
    wins = 0
    for a, b in subperiods:
        s, sb = sub(nav, a, b), sub(bench, a, b)
        if len(s) > 20:
            ex = cagr(s) - cagr(sb)
            out[f"excess_{a[:4]}_{b[:4]}"] = ex
            wins += ex > 0
    out["subperiod_wins"] = wins
    return out


def trade_stats(tr: pd.DataFrame) -> dict:
    if tr is None or tr.empty:
        return dict(n_trades=0)
    w, l = tr[tr["pnl"] > 0], tr[tr["pnl"] <= 0]
    tot = tr["pnl"].sum()
    top = tr.sort_values("pnl", ascending=False).head(max(1, int(np.ceil(len(tr) * 0.1))))
    return dict(n_trades=len(tr), win_rate=len(w) / len(tr), avg_win=w["ret"].mean() if len(w) else np.nan,
                avg_loss=l["ret"].mean() if len(l) else np.nan,
                payoff=(w["ret"].mean() / -l["ret"].mean()) if len(w) and len(l) and l["ret"].mean() < 0 else np.nan,
                hold_p25=tr["hold_days"].quantile(.25), hold_median=tr["hold_days"].median(),
                hold_p75=tr["hold_days"].quantile(.75), hold_max=int(tr["hold_days"].max()),
                top10pct_pnl_share=top["pnl"].sum() / tot if tot > 0 else np.nan,
                total_pnl=tot)


def exit_reason_share(tr: pd.DataFrame) -> pd.Series:
    return tr["reason"].value_counts(normalize=True) if tr is not None and len(tr) else pd.Series(dtype=float)


def portfolio_stats(res: dict) -> dict:
    nav = res["nav"]
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return dict(avg_holdings=nav["n_hold"].mean(), cash_idle=(nav["cash"] / nav["nav"]).mean(),
                annual_turnover=res["turnover"] / nav["nav"].mean() / yrs if yrs > 0 else np.nan)


def drop_top_stock(res: dict, bench: pd.Series) -> dict:
    """成功標準 6：拿掉貢獻最大的那檔個股（其全部交易損益）後，年化報酬是否仍贏 0050（以損益平移淨值近似）。"""
    tr = res["trades"]
    if tr is None or tr.empty:
        return {}
    by = tr.groupby("stock_id")["pnl"].sum().sort_values(ascending=False)
    top, pnl = by.index[0], by.iloc[0]
    nav = res["nav"]["nav"].copy()
    for r in tr[tr["stock_id"] == top].itertuples():
        nav[nav.index >= r.exit_date] -= r.pnl
    return dict(top_stock=top, top_pnl=pnl, cagr_without_top=cagr(nav), bench_cagr=cagr(bench.reindex(nav.index).ffill()))
