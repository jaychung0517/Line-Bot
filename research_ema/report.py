"""Special EMA long/short swing daily baseline: verdict and report (design §7, §8).

Usage
  python -m research_ema.report --stocks OUT --index OUT --md research_ema/reports/special_ema_baseline_20261216.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_ema.engine import curve_metrics, trade_stats

MODE = {"both": "both ways", "long": "long only", "short": "short only"}
GB = {"base": "fixed 30% giveback", "step": "stepped"}
COSTL = {"main": "main cost", "cons": "conservative cost"}
INST = {"tx": "TX futures", "e50": "0050"}
LEG = {"hold": "hold leg", "swing": "swing leg"}
KIND = {"first": "first entry", "reentry": "re-entry"}


def _cost(version: str) -> str:
    return version.rsplit("_", 1)[1]


def label(version: str) -> str:
    p = version.split("_")
    if p[0] in INST:
        return f"{INST[p[0]]}｜{MODE[p[1]]}｜{GB[p[2]]}｜{COSTL[p[3]]}"
    return f"{MODE[p[0]]}｜{GB[p[1]]}｜{COSTL[p[2]]}"


def effective_line(vd: dict) -> str:
    ok = [label(v) for v, d in vd.items() if d["effective"]]
    return "; ".join(ok) if ok else "none"


def _halves(trades: pd.DataFrame, version: str, cut: str) -> tuple[float, float]:
    t = trades[trades["version"] == version]
    return t.loc[t["entry_date"] < cut, "net_pct"].mean(), t.loc[t["entry_date"] >= cut, "net_pct"].mean()


def verdict_stocks(metrics: pd.DataFrame, trades: pd.DataFrame, version: str) -> dict:
    a1, a2 = _halves(trades, version, "2022-01-01")
    x = metrics[metrics["version"] == version].set_index("code")
    bh = metrics[metrics["version"] == f"bh_{_cost(version)}"].set_index("code")["mar"].reindex(x.index)
    beat = (x["mar"] > bh).to_numpy()
    el = x["eligible"].to_numpy(bool)
    share = float(beat[el].mean()) if el.any() else np.nan
    a_pass, b_pass = bool(a1 > 0 and a2 > 0), bool(share > 0.5)
    return {"a_first": a1, "a_second": a2, "a_pass": a_pass, "n_eligible": int(el.sum()), "b_share": share,
            "b_share_all": float(beat.mean()), "b_pass": b_pass, "effective": a_pass and b_pass}


def verdict_index(metrics: pd.DataFrame, trades: pd.DataFrame, version: str) -> dict:
    a1, a2 = _halves(trades, version, "2013-01-01")
    m = metrics.set_index("version")["mar"]
    mar, bh = m[version], m[f"bh_0050_{_cost(version)}"]
    a_pass, b_pass = bool(a1 > 0 and a2 > 0), bool(mar > bh)
    return {"a_first": a1, "a_second": a2, "a_pass": a_pass, "mar": mar, "bh_mar": bh, "b_pass": b_pass,
            "effective": a_pass and b_pass}


def _md(df: pd.DataFrame, nd: int = 2) -> str:
    def f(v):
        if isinstance(v, (bool, np.bool_)):
            return "✓" if v else "✗"
        if isinstance(v, (float, np.floating)):
            return "—" if not np.isfinite(v) else f"{v:,.{nd}f}"
        return str(v)
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" if i == 0 else "---:" for i in range(len(cols))) + "|"]
    lines += ["| " + " | ".join(f(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def _trade_table(t: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (leg, kind, side), g in t.groupby(["leg", "kind", "side"]):
        s = trade_stats(g)
        rows.append({"leg": LEG[leg], "type": KIND[kind], "direction": "long" if side > 0 else "short", "trades": s["n"],
                     "win rate%": s["win"] * 100, "avg%": s["mean"], "median%": s["median"], "payoff ratio": s["payoff"],
                     "profit factor": s["pf"], "avg bars held": s["bars"]})
    s = trade_stats(t)
    rows.append({"leg": "all", "type": "", "direction": "", "trades": s["n"], "win rate%": s["win"] * 100, "avg%": s["mean"],
                 "median%": s["median"], "payoff ratio": s["payoff"], "profit factor": s["pf"], "avg bars held": s["bars"]})
    return pd.DataFrame(rows)


def stocks_section(m: pd.DataFrame, t: pd.DataFrame) -> tuple[list[str], dict]:
    vers = [v for v in m["version"].unique() if not v.startswith("bh_")]
    order = [f"{a}_{b}_{c}" for a in ("both", "long") for b in ("base", "step") for c in ("main", "cons")]
    vers = [v for v in order if v in vers]
    vd = {v: verdict_stocks(m, t, v) for v in vers}
    L = ["## 2. Individual stocks", ""]
    n_all = m["code"].nunique()
    el = m[m["version"] == "bh_main"]["eligible"]
    L += [f"- Stocks: {n_all:,} with ≥70 tradable bars; {int(el.sum()):,} counted in \"beats buy-and-hold\" "
          "(≥250 bars after warmup, and ≥50% of evaluation days meet the 1,000-lot average-volume threshold).",
          f"- Trades: {len(t):,} (each opening and closing of each leg counts as one, all versions combined).", "",
          "### 2.1 Verdict (criteria fixed before running)", "",
          "(a) Average net return per trade > 0 in both 2016–2021 and 2022–2026; "
          "(b) more than half of liquid stocks have annualized return ÷ max drawdown (MAR) above their own buy-and-hold.", ""]
    L.append(_md(pd.DataFrame([{"version": label(v), "2016–21 avg per trade%": d["a_first"], "2022–26 avg per trade%": d["a_second"],
                                "(a)": d["a_pass"], "share of liquid stocks beating B&H%": d["b_share"] * 100,
                                "share of all stocks%": d["b_share_all"] * 100, "(b)": d["b_pass"],
                                "effective": d["effective"]} for v, d in vd.items()])))
    L += ["", "### 2.2 Per-stock account distribution (liquid stocks, main cost)", ""]
    rows = []
    for v in [x for x in vers if x.endswith("main")] + ["bh_main"]:
        x = m[(m["version"] == v) & m["eligible"]]
        rows.append({"version": "buy-and-hold" if v == "bh_main" else label(v),
                     "median annualized%": x["cagr"].median() * 100,
                     "annualized 25th%": x["cagr"].quantile(.25) * 100, "annualized 75th%": x["cagr"].quantile(.75) * 100,
                     "median max drawdown%": x["mdd"].median() * 100, "median MAR": x["mar"].median(),
                     "median time in market%": x["exposure"].median() * 100 if v != "bh_main" else 100.0})
    L.append(_md(pd.DataFrame(rows)))
    for v in ("both_base_main", "long_base_main"):
        L += ["", f"### 2.3 Per-trade stats: {label(v)} (all stocks)", "", _md(_trade_table(t[t["version"] == v]))]
    L += ["", "### 2.4 Yearly average return (equal-weighted average of liquid stocks' accounts, main cost)", ""]
    yc = [c for c in m.columns if c.startswith("y20")]
    rows = []
    for c in yc:
        r = {"year": c[1:]}
        for v, nm in (("both_base_main", "both ways"), ("long_base_main", "long only"), ("bh_main", "buy-and-hold")):
            r[nm + "%"] = m[(m["version"] == v) & m["eligible"]][c].mean() * 100
        rows.append(r)
    L.append(_md(pd.DataFrame(rows)))
    return L, vd


def index_section(m: pd.DataFrame, t: pd.DataFrame, curves: pd.DataFrame) -> tuple[list[str], dict]:
    vers = [v for v in m["version"] if v.split("_")[0] in INST]
    vd = {v: verdict_index(m, t, v) for v in vers}
    L = ["## 3. Index (2000-01-04 to 2026-12-15)", "", "### 3.1 Verdict (criteria fixed before running)", "",
         "(a) Average net return per trade > 0 in both 2000–2012 and 2013–2026; (b) full-period MAR above buy-and-hold 0050.", ""]
    L.append(_md(pd.DataFrame([{"version": label(v), "2000–12 avg per trade%": d["a_first"], "2013–26 avg per trade%": d["a_second"],
                                "(a)": d["a_pass"], "MAR": d["mar"], "B&H 0050 MAR": d["bh_mar"], "(b)": d["b_pass"],
                                "effective": d["effective"]} for v, d in vd.items()]), 3))
    L += ["", "### 3.2 Curves (main cost and benchmarks)", ""]
    show = [v for v in vers if v.endswith("main")] + ["bh_0050_main", "b_filter", "cash"]
    names = {"bh_0050_main": "Buy-and-hold 0050", "b_filter": "B trend filter (earlier study)", "cash": "Cash 1%"}
    x = m.set_index("version").loc[show]
    seg = [c for c in m.columns if c.startswith("seg_")]
    L.append(_md(pd.DataFrame({"version": [(names[v] if v in names else label(v)) for v in show],
                               "annualized%": x["cagr"].to_numpy() * 100, "max drawdown%": x["mdd"].to_numpy() * 100,
                               "MAR": x["mar"].to_numpy(), "worst year%": x["worst_year"].to_numpy() * 100,
                               "time in market%": x["exposure"].to_numpy() * 100, "growth multiple": x["final"].to_numpy(),
                               **{s[4:] + " ann.%": x[s].to_numpy() * 100 for s in seg}})))
    L += ["", "### 3.3 After the course (2022-01-03 onward, not part of the verdict)", ""]
    c = curves[curves["date"] >= "2022-01-03"].reset_index(drop=True)
    rows = []
    for v in show:
        e = (1 + 0.01 / 252) ** np.arange(len(c)) if v == "cash" else c[v].to_numpy(float)
        mm = curve_metrics(c["date"].to_numpy(), e / e[0])
        rows.append({"version": (names[v] if v in names else label(v)), "annualized%": mm["cagr"] * 100, "max drawdown%": mm["mdd"] * 100, "MAR": mm["mar"]})
    L.append(_md(pd.DataFrame(rows)))
    key = ["tx_both_base_main", "tx_long_base_main", "tx_short_base_main", "e50_long_base_main", "bh_0050_main", "b_filter"]
    L += ["", "### 3.4 Yearly returns (%)", ""]
    yc = [col for col in m.columns if col.startswith("y20")]
    ym = m.set_index("version").loc[key, yc].T * 100
    ym.columns = ["TX both ways", "TX long only", "TX short only", "0050 long only", "Buy-and-hold 0050", "B filter"]
    ym.insert(0, "year", [y[1:] for y in yc])
    L.append(_md(ym.reset_index(drop=True), 1))
    for v in ("tx_both_base_main", "tx_long_base_main", "tx_short_base_main", "e50_long_base_main"):
        L += ["", f"### 3.5 Per-trade stats: {label(v)}", "", _md(_trade_table(t[t["version"] == v]))]
    return L, vd


def build_report(stocks_out: Path, index_out: Path) -> str:
    sm = pd.read_parquet(stocks_out / "stocks_metrics.parquet")
    st = pd.read_parquet(stocks_out / "stocks_trades.parquet")
    im = pd.read_csv(index_out / "index_metrics.csv")
    it = pd.read_csv(index_out / "index_trades.csv")
    ic = pd.read_parquet(index_out / "index_curves.parquet")
    sL, svd = stocks_section(sm, st)
    iL, ivd = index_section(im, it, ic)
    sb, ib = svd["both_base_main"], ivd["tx_both_base_main"]
    L = ["# Yang Yun-Hsiang special EMA long/short swing｜daily baseline backtest report", "",
         "> Design: `docs/superpowers/specs/2026-12-16-special-ema-baseline-design.md`; code: `research_ema/`.",
         "> Special EMA23 (K=1/23, same as standard EMA45), ±1%/±3% filter, hold/swing legs 50/50, swing leg +10% trailing stop and re-entry; "
         "close-confirmed, filled at next-day open; costs deducted. Daily version only; the course's 30-minute version is not verified.", "",
         "## 1. Conclusion", "",
         f"- **Individual stocks (both ways, fixed 30% giveback, main cost): {'effective' if sb['effective'] else 'not effective'}.** "
         f"Average per trade {sb['a_first']:.2f}% in 2016–21 and {sb['a_second']:.2f}% in 2022–26; "
         f"{sb['b_share'] * 100:.0f}% of liquid stocks beat their own buy-and-hold on MAR (need > 50%).",
         f"- **Index (TX both ways, fixed 30% giveback, main cost): {'effective' if ib['effective'] else 'not effective'}.** "
         f"Average per trade {ib['a_first']:.2f}% in 2000–12 and {ib['a_second']:.2f}% in 2013–26; "
         f"MAR {ib['mar']:.3f} vs buy-and-hold 0050 {ib['bh_mar']:.3f}.",
         f"- Other versions passing both criteria — stocks: {effective_line(svd)}; index: {effective_line(ivd)}.",
         "- Pass/fail for every version (long only, short only, stepped tightening, conservative cost, 0050) is in the verdict tables in §2.1 and §3.1.", ""]
    L += sL + [""] + iL
    L += ["", "## 4. Limitations", "",
          "- Daily only: the course mainly uses 30-minute bars for stocks and 5-minute bars for the index; this test cannot speak for those versions.",
          "- Survivorship bias: 46 of the 148 common stocks delisted after 2016 have no price data, which makes stock results look somewhat better.",
          "- Short selling assumes stock borrow is always available (with a 0.08% borrow fee), ignoring forced buy-ins and margin-short limits; optimistic.",
          "- Daily bars can't show whether the high or the low came first, so the trailing stop uses the conservative ordering (a day that activates it cannot also stop out that day).",
          "- 0050 before its 2003-06-30 listing is simulated from the index plus an assumed dividend; the B filter executes at T+1 close, unlike this strategy's next-day open.",
          "- Idle cash earns 1% a year; stock and 0050 positions earn no interest; TX equity always earns interest."]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stocks", required=True, type=Path)
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--md", required=True, type=Path)
    a = ap.parse_args()
    a.md.parent.mkdir(parents=True, exist_ok=True)
    a.md.write_text(build_report(a.stocks, a.index))


if __name__ == "__main__":
    main()
