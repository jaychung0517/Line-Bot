"""Special EMA long/short swing: index (design §6). Signal from TAIEX; trades in TX futures (long+short / long only / short only) and 0050 (long only).

Usage
  python -m research_ema.index --raw RAW --out OUT [--fetch --end 2026-12-15]
RAW comes from research_index.fetch (FinMind raw JSON; not committed to GitHub).
Outputs: index_metrics.csv, index_trades.csv, index_curves.parquet, index_qa.json
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research_ema.engine import Bars, Costs, Rules, buy_hold, curve_metrics, simulate, yearly_returns
from research_index.instruments import DIV_PRE2003, FEE_50

START = "2000-01-04"
SEGMENTS = [("2000–02", "2000", "2002"), ("2003–09", "2003", "2009"), ("2010–19", "2010", "2019"),
            ("2020–26", "2020", "2026")]
COST = {"tx_main": Costs(fee=0.0, fut=0.00014), "tx_cons": Costs(fee=0.0, fut=0.00028),
        "e50_main": Costs(fee=0.001425 * 0.28, sell_tax=0.001), "e50_cons": Costs(fee=0.001425, sell_tax=0.001, slip_ticks=1)}
INDEX_VERSIONS = [(f"{inst}_{mode}_{g}_{k}", inst, Rules(mode=mode, giveback=g, price_limit=False, margin_interest=inst == "tx"),
                   COST[f"{inst}_{k}"])
                  for inst, modes in (("tx", ("both", "long", "short")), ("e50", ("long",)))
                  for mode in modes for g in ("base", "step") for k in ("main", "cons")]


def _load(raw: Path, name: str) -> pd.DataFrame:
    return pd.DataFrame(json.loads((raw / name).read_text())["data"])


def tx_continuous(raw: Path) -> pd.DataFrame:
    """Day session, monthly contracts, front month each day; chain factor k_t = continuous close ÷ front close, O/H/L × k_t."""
    x = _load(raw, "TaiwanFuturesDaily_TX.json")
    x = x[(x["trading_session"] == "position") & x["contract_date"].str.fullmatch(r"\d{6}") & (x["close"] > 0)
          & (x["volume"] > 0)].sort_values(["date", "contract_date"])
    front = x.groupby("date").first().reset_index()
    close = x.set_index(["date", "contract_date"])["close"]
    cont = [100.0 * front.at[0, "close"] / front.at[0, "close"]]
    for k in range(1, len(front)):
        p = close.get((front.at[k - 1, "date"], front.at[k, "contract_date"]))
        r = front.at[k, "close"] / p - 1 if p and p > 0 else 0.0
        cont.append(cont[-1] * (1 + r))
    cont = np.array(cont) * front.at[0, "close"] / 100.0
    kf = cont / front["close"].to_numpy(float)
    return pd.DataFrame({"date": front["date"], "o": front["open"] * kf, "h": front["max"] * kf, "l": front["min"] * kf,
                         "c": cont, "contract": front["contract_date"],
                         "roll": (front["contract_date"] != front["contract_date"].shift()).to_numpy() & (front.index > 0)})


def etf50_ohlc(raw: Path, taiex: pd.DataFrame) -> pd.DataFrame:
    """Dividend/split-adjusted after listing; before listing, back-filled from the listing-day close using TAIEX daily return + (dividend − fee)/252, OHL scaled by TAIEX."""
    from research_index.series import adjusted_etf
    px = _load(raw, "TaiwanStockPrice_0050.json")
    div = _load(raw, "TaiwanStockDividendResult_0050.json")
    ir = taiex.set_index("date")["taiex_close"].pct_change()
    a = adjusted_etf(px, div if len(div) else None, ir, 1)
    m = (a["adj"] / a["raw"]).to_numpy()
    p = px[px["close"] > 0].drop_duplicates("date").sort_values("date").reset_index(drop=True)
    act = pd.DataFrame({"date": a["date"], "o": p["open"] * m, "h": p["max"] * m, "l": p["min"] * m, "c": a["adj"],
                        "src": "actual"})
    t = taiex.sort_values("date").reset_index(drop=True)
    first = act["date"].iloc[0]
    i0 = int(np.flatnonzero(t["date"].to_numpy() == first)[0])
    drift = (DIV_PRE2003 - FEE_50) / 252
    lvl = np.empty(i0)
    nxt = act["c"].iloc[0]
    for i in range(i0 - 1, -1, -1):
        nxt = nxt / (t.at[i + 1, "taiex_close"] / t.at[i, "taiex_close"] + drift)
        lvl[i] = nxt
    s = lvl / t["taiex_close"].to_numpy(float)[:i0]
    sim = pd.DataFrame({"date": t["date"][:i0], "o": t["taiex_open"][:i0] * s, "h": t["taiex_high"][:i0] * s,
                        "l": t["taiex_low"][:i0] * s, "c": lvl, "src": "sim"})
    return pd.concat([sim, act], ignore_index=True)


def index_frame(raw: Path) -> tuple[pd.DataFrame, dict]:
    from research_index.series import taiex as load_taiex
    t = load_taiex(raw).reset_index(drop=True)
    tx = tx_continuous(raw).add_prefix("tx_").rename(columns={"tx_date": "date"})
    e = etf50_ohlc(raw, t).add_prefix("e50_").rename(columns={"e50_date": "date"})
    df = t.merge(tx, on="date", how="left").merge(e, on="date", how="left")
    qa = {"rows": len(df), "range": [df["date"].iloc[0], df["date"].iloc[-1]],
          "tx_missing": int(df["tx_c"].isna().sum()), "e50_missing": int(df["e50_c"].isna().sum()),
          "tx_rolls": int(df["tx_roll"].fillna(False).sum())}
    for k in ("o", "h", "l", "c"):                       # missing TX/0050 day: flat bar at previous close
        for p in ("tx_", "e50_"):
            df[p + k] = df[p + k].fillna(df[p + "c"].ffill()) if k != "c" else df[p + k].ffill()
    df["tx_roll"] = df["tx_roll"].astype("boolean").fillna(False).astype(bool)
    return df, qa


def _bars(df: pd.DataFrame, inst: str) -> Bars:
    c = df[f"{inst}_c"].to_numpy(float)
    n = len(df)
    tick = np.full(n, 1.0) if inst == "tx" else c * 0.0008      # 0050 ≈ one 0.05 tick (approx 0.08% of price)
    return Bars(date=df["date"].to_numpy(str), o=df[f"{inst}_o"].to_numpy(float), h=df[f"{inst}_h"].to_numpy(float),
                l=df[f"{inst}_l"].to_numpy(float), c=c, sc=df["taiex_close"].to_numpy(float),
                sh=df["taiex_high"].to_numpy(float), sl=df["taiex_low"].to_numpy(float), tick=tick,
                can_enter=np.ones(n, bool), roll=df["tx_roll"].to_numpy(bool) if inst == "tx" else np.zeros(n, bool))


def _row(name, dates, eq, inm=None):
    m = curve_metrics(dates, eq, inm)
    y = yearly_returns(dates, eq)
    seg = {}
    s = pd.Series(eq, index=pd.Index(dates).str[:4])
    for lab, a, b in SEGMENTS:
        x = s[(s.index >= a) & (s.index <= b)]
        before = s[s.index < a]
        base = before.iloc[-1] if len(before) else x.iloc[0]
        n_years = int(b) - int(a) + 1 if b < "2026" else (pd.Timestamp(str(dates[-1])) - pd.Timestamp(f"{a}-01-01")).days / 365.25
        seg[f"seg_{lab}"] = (x.iloc[-1] / base) ** (1 / n_years) - 1 if len(x) and x.iloc[-1] > 0 else np.nan
    return {"version": name, **m, "worst_year": min(y.values()), **seg, **{f"y{k}": v for k, v in y.items()}}


def b_filter_curve(raw: Path, start: str) -> pd.DataFrame:
    """Earlier study's B trend filter (below EMA60 by >2% → cash, back above by 2% → buy; T+1 close execution, 1% cash interest)."""
    from research_index.engine import Costs as ICosts, simulate as isim
    from research_index.instruments import daily_returns
    from research_index.series import build
    from research_index.strategies import trend_filter
    series, _ = build(raw)
    full = daily_returns(series)
    target, trade = trend_filter(full[["date", "taiex_close"]], 0.0, 60, 0.02)
    mask = (full["date"] >= start).to_numpy()
    sub = full[mask].reset_index(drop=True)
    return isim(sub, target[mask].reset_index(drop=True), pd.Series(np.asarray(trade)[mask]),
                initial={"w_50": 1.0}, costs=ICosts())


def run_index(raw: Path, out: Path, start_date: str = START) -> None:
    df, qa = index_frame(raw)
    start = int(np.flatnonzero(df["date"].to_numpy() >= start_date)[0])
    assert start >= 69, "warmup less than 69 bars"
    dates = df["date"].to_numpy(str)[start:]
    rows, trades, curves = [], [], {"date": dates}
    for name, inst, rules, costs in INDEX_VERSIONS:
        eq, inm, tr = simulate(_bars(df, inst), start, rules, costs)
        rows.append(_row(name, dates, eq, inm))
        trades += [{"version": name, **t} for t in tr]
        curves[name] = eq
    for k in ("main", "cons"):
        eq = buy_hold(_bars(df, "e50"), start, COST[f"e50_{k}"])
        rows.append(_row(f"bh_0050_{k}", dates, eq))
        curves[f"bh_0050_{k}"] = eq
    bf = b_filter_curve(raw, start_date)
    bf = bf.set_index("date")["equity"].reindex(dates).ffill().to_numpy()
    rows.append(_row("b_filter", dates, bf / bf[0]))
    curves["b_filter"] = bf / bf[0]
    cash = (1 + 0.01 / 252) ** np.arange(len(dates))
    rows.append(_row("cash", dates, cash))
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "index_metrics.csv", index=False)
    pd.DataFrame(trades).to_csv(out / "index_trades.csv", index=False)
    pd.DataFrame(curves).to_parquet(out / "index_curves.parquet", index=False)
    qa["start"] = dates[0]
    qa["e50_sim_until"] = str(df.loc[df["e50_src"] == "sim", "date"].max())
    (out / "index_qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--end", default="2026-12-15")
    a = ap.parse_args()
    if a.fetch:
        from research_index.fetch import fetch
        fetch(a.raw, a.end)
    run_index(a.raw, a.out)


if __name__ == "__main__":
    main()
