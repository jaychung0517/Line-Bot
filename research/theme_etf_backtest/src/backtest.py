"""主題股票池的簡單歷史回測（探索性研究，非事先登錄；不改動 fundamental_valuation_backtest 的鎖定設定）。

問題：把選股範圍限定在「當時」的 AI／科技主題指數成分股，是否比全市場更好、能否贏 0050？

比較線（同一期間、皆含息、扣成本）：
  A  0050
  B  主題 ETF 本身（00881／00952，含息）
  C  主題成分股等權（每次定審生效日再平衡）
  D  基本面估值策略「限定在主題成分股」：鎖定主組合（X4b＋EPS B＋營收 20%＋F4）與階段 1 基準（X2）
  E  同一策略在全市場（對照）

用法：PYTHONPATH=. python -m research.theme_etf_backtest.src.backtest --panel PANEL --raw RAW
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from research.fundamental_valuation_backtest.src import metrics
from research.fundamental_valuation_backtest.src import run as R

ROOT = Path(__file__).resolve().parents[1]
FVB = ROOT.parent / "fundamental_valuation_backtest"
END = "2026-12-04"
ETF = {"tech_leaders": "00881", "ai50": "00952"}
NAMES = {"tech_leaders": "科技龍頭通訊（原 5G+，00881 追蹤）", "ai50": "優選 AI 50（00952 追蹤）"}


def membership(md, cons: pd.DataFrame, key: str) -> np.ndarray:
    """(日期 × 股票) 布林：當天是否為該指數成分股（定審生效日起算）。"""
    c = cons[cons["index"] == key]
    eff = sorted(pd.to_datetime(c["effective_date"].unique()))
    m = np.zeros((len(md.dates), len(md.stocks)), bool)
    for i, d in enumerate(eff):
        nxt = eff[i + 1] if i + 1 < len(eff) else pd.Timestamp("2100-01-01")
        rows = (md.dates >= d) & (md.dates < nxt)
        for s in c.loc[pd.to_datetime(c["effective_date"]) == d, "stock_id"]:
            j = md.col.get(s)
            if j is not None:
                m[rows, j] = True
    return m


def basket_ew(md, mem: np.ndarray, start, end, capital, costs) -> pd.Series:
    """成分股等權：定審生效日（及起始日）以收盤價再平衡；期間內買進持有（權重漂移）。
    成本：買 手續費 0.1425%×折扣＋滑價；賣 再加證交稅 0.3%。"""
    t0, t1 = md.dates.searchsorted(pd.Timestamp(start)), md.dates.searchsorted(pd.Timestamp(end), "right") - 1
    adj = md.adj_close
    fee = costs["commission_rate"] * costs["commission_discount"]
    buy_c, sell_c = fee + costs["slippage"], fee + costs["slippage"] + costs["tax_sell"]
    nav = np.full(t1 - t0 + 1, np.nan)
    w = np.zeros(len(md.stocks))          # 目前持有金額
    cash = capital
    prev_mem = None
    for k, t in enumerate(range(t0, t1 + 1)):
        if k > 0:
            r = adj[t] / adj[t - 1]
            r = np.where(np.isfinite(r), r, 1.0)         # 停牌：不變
            w = w * r
        cur = mem[t] & np.isfinite(adj[t])
        if prev_mem is None or not np.array_equal(cur, prev_mem):
            total = cash + w.sum()
            tgt = np.zeros_like(w)
            if cur.any():
                tgt[cur] = total / cur.sum()
            sell = np.clip(w - tgt, 0, None).sum()
            buy = np.clip(tgt - w, 0, None).sum()
            cost = sell * sell_c + buy * buy_c
            tgt *= (total - cost) / total if total > 0 else 0
            w, cash, prev_mem = tgt, total - cost - tgt.sum(), cur
        nav[k] = cash + w.sum()
    return pd.Series(nav, index=md.dates[t0:t1 + 1])


def etf_nav(raw: Path, code: str, cal: pd.DatetimeIndex, start, end, capital, costs) -> pd.Series:
    px = pd.DataFrame(json.load(open(raw / f"TaiwanStockPrice_{code}.json"))["data"])
    dv = pd.DataFrame(json.load(open(raw / f"TaiwanStockDividendResult_{code}.json"))["data"])
    px["date"] = pd.to_datetime(px["date"])
    c = px.set_index("date")["close"].replace(0, np.nan).reindex(cal).ffill()
    f = pd.Series(1.0, index=cal)
    for r in dv.itertuples():
        d = pd.Timestamp(r.date)
        if d in f.index and r.before_price > 0 and r.after_price > 0:
            f[d] *= r.after_price / r.before_price
    adj = c / f.cumprod()
    s = adj.loc[pd.Timestamp(start):pd.Timestamp(end)].dropna()
    fee = costs["commission_rate"] * costs["commission_discount"]
    return s / s.iloc[0] * capital * (1 - fee - costs["slippage"])


def summarize(nav: pd.Series, b0050: pd.Series) -> dict:
    nav, b = nav.dropna(), b0050.reindex(nav.dropna().index)
    return dict(cagr=metrics.cagr(nav), bench_cagr=metrics.cagr(b), excess=metrics.cagr(nav) - metrics.cagr(b),
                mdd=metrics.max_drawdown(nav)["mdd"], ir=metrics.info_ratio(nav, b),
                total=nav.iloc[-1] / nav.iloc[0] - 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--raw", required=True)
    a = ap.parse_args()
    raw = Path(a.raw)
    locked = yaml.safe_load((FVB / "config_locked.yaml").read_text(encoding="utf-8"))
    ctx = R.Context(locked, Path(a.panel))
    cons = pd.read_csv(ROOT / "data" / "constituents.csv", dtype={"stock_id": str})
    cap, costs = locked["portfolio"]["initial_capital"], locked["costs"]
    lk = locked["locked"]
    strategies = {
        "鎖定主組合（X4b＋EPS B＋營收 20%＋F4，N=10）": dict(exit_method="X4b", n=10, eps_version="B",
                                                       rev_thr=0.2, opt_filter="F4", base_x3=lk["base_x3"]),
        "鎖定主組合，N=5": dict(exit_method="X4b", n=5, eps_version="B", rev_thr=0.2, opt_filter="F4",
                            base_x3=lk["base_x3"]),
        "階段 1 基準（X2，N=10）": dict(exit_method="X2", n=10),
    }
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    rows, navs = [], {}
    full_elig = ctx.elig.copy()
    for key in ("tech_leaders", "ai50"):
        start = cons.loc[cons["index"] == key, "effective_date"].min()
        mem = membership(ctx.md, cons, key)
        b = ctx.bench(start, END, cap)
        b0050 = b["0050"]
        lines = {"A 0050": b0050,
                 f"B 主題 ETF {ETF[key]}": etf_nav(raw, ETF[key], ctx.mcal, start, END, cap, costs),
                 "C 成分股等權": basket_ew(ctx.md, mem, start, END, cap, costs)}
        for lab, kw in strategies.items():
            ctx.elig = full_elig & mem
            kw = dict(kw)
            p, s, res, _ = R.run_combo(ctx, (start, END), kw.pop("exit_method"), kw.pop("n"), **kw)
            lines[f"D 主題內：{lab}"] = res["nav"]["nav"]
            ctx.elig = full_elig
            p, s2, res2, _ = R.run_combo(ctx, (start, END), p["exit"], p["n"], eps_version=p["eps_version"],
                                         rev_thr=p["rev_thr"], opt_filter=None if p["filter"] == "無" else p["filter"],
                                         base_x3=lk["base_x3"])
            lines[f"E 全市場：{lab}"] = res2["nav"]["nav"]
            rows_extra = {"avg_holdings_theme": res["nav"]["n_hold"].mean(), "trades_theme": len(res["trades"]),
                          "cash_idle_theme": (res["nav"]["cash"] / res["nav"]["nav"]).mean()}
            print(key, lab, rows_extra)
        for lab, nav in lines.items():
            s = summarize(nav, b0050)
            rows.append({"index": key, "index_name": NAMES[key], "start": start, "end": END, "line": lab, **s})
            navs[(key, lab)] = nav
        ctx.elig = full_elig
    tab = pd.DataFrame(rows)
    tab.to_csv(out / "summary.csv", index=False)
    nv = pd.concat({f"{k}|{l}": v for (k, l), v in navs.items()}, axis=1)
    nv.to_parquet(out / "navs.parquet")
    with pd.option_context("display.width", 200):
        print(tab.assign(**{c: tab[c].map(lambda x: f"{x:.1%}") for c in ("cagr", "bench_cagr", "excess", "mdd", "total")},
                         ir=tab["ir"].round(2)).drop(columns=["index_name", "end"]).to_string(index=False))


if __name__ == "__main__":
    main()
