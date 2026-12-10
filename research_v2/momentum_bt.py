"""動能突破（均線多頭排列＋N 日新高，固定持有 H 日）投組回測 v1。

規則（CubeLV 版本，T 日收盤後判斷）：
  MA50 > MA100 > MA200、收盤 > MA50、收盤為近 N 個交易日最高收盤。
  T+1 開盤買進（開盤相對 T 收盤 ≥ +9.5% 視為漲停買不到，略過）；持有 H 個交易日後以收盤賣出。
  最多同時 10 檔，每檔投入「前一日權益 ÷ 10」（現金不足則用剩餘現金）；同日訊號多於空位時，以近 20 日均成交值高者優先。
資料：V2 artifact 的全市場普通股日 K（2016-01～2026-11-13），用官方還原係數向後還原（報酬含息）；
      股票池＝訊號日前 5 日均量 ≥ 200 張（同主程式預篩）。下市／資料中斷的持股以最後一筆收盤出場。
成本：NONE（不計）、MAIN（手續費 2.8 折＋證交稅 0.3%）、CONS（全額手續費＋證交稅＋單邊 0.1% 滑價）。
比較基準：0050 還原（含息）與加權指數（價格指數，不含息）。
用法：python -m research_v2.momentum_bt --data V2_ARTIFACT_DIR --out DIR
"""
import argparse
import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.events import load_panel, load_taiex
from research_v2.mainline.features import pit_adjusted

START = "2017-01-03"
SLOTS = 10
LIMIT_UP = 0.095
MIN_VOL5 = 200_000


@dataclass(frozen=True)
class Cost:
    name: str
    fee: float
    tax: float
    slip: float


COSTS = {"NONE": Cost("NONE", 0.0, 0.0, 0.0),
         "MAIN": Cost("MAIN", 0.001425 * 0.28, 0.003, 0.0),
         "CONS": Cost("CONS", 0.001425, 0.003, 0.001)}


@dataclass(frozen=True)
class Variant:
    n_high: int = 80
    hold: int = 20
    cost: str = "MAIN"
    regime: str = "NONE"   # NONE／MA200（加權指數 T 日收盤 > 其 MA200 才進場）／MA60
    label: str = ""


def wide(panel: pd.DataFrame, col: str, dates: list[str]) -> pd.DataFrame:
    return panel.pivot(index="date", columns="code", values=col).reindex(dates)


def prepare(data_dir: Path, factors: Path):
    panel, cal = load_panel(data_dir, factors)
    a = pit_adjusted(panel)
    dates = cal
    C = wide(a, "a_close", dates)
    O = wide(a, "a_open", dates)
    V = wide(a, "volume", dates).astype(float)
    M = wide(a, "money", dates).astype(float)
    # 上市期間內才 ffill（避免下市後價格延伸）
    first = C.apply(lambda s: s.first_valid_index())
    last = C.apply(lambda s: s.last_valid_index())
    idx = pd.Series(range(len(dates)), index=dates)
    fi = first.map(idx).to_numpy()
    li = last.map(idx).to_numpy()
    rows = np.arange(len(dates))[:, None]
    alive = (rows >= fi[None, :]) & (rows <= li[None, :])
    Cf = C.ffill().where(alive)
    ma = {n: Cf.rolling(n, min_periods=n).mean() for n in (50, 100, 200)}
    trend = (ma[50] > ma[100]) & (ma[100] > ma[200]) & (Cf > ma[50]) & C.notna()
    vol5 = V.fillna(0).rolling(5, min_periods=5).mean().shift(1)
    liquid = vol5 >= MIN_VOL5
    money20 = M.fillna(0).rolling(20, min_periods=20).mean()
    hi = {n: Cf.rolling(n, min_periods=n).max() for n in (60, 80, 100, 120)}
    sig = {n: (trend & liquid & (Cf >= hi[n])).to_numpy() for n in hi}
    taiex = load_taiex(data_dir).set_index("date")["close"].reindex(dates).ffill()
    regime = {"NONE": np.ones(len(dates), bool),
              "MA200": (taiex > taiex.rolling(200).mean()).to_numpy(),
              "MA60": (taiex > taiex.rolling(60).mean()).to_numpy()}
    t_end = int(np.nanmax(li))  # 個股資料最後一天（加權指數日曆可能更長）
    return dict(t_end=t_end, dates=dates, codes=list(C.columns), O=O.to_numpy(), C=C.to_numpy(), Cf=Cf.to_numpy(),
                last=li, money20=money20.to_numpy(), sig=sig, regime=regime, taiex=taiex)


def benchmark_0050(data_dir: Path, factors: Path, dates: list[str]) -> pd.Series:
    px = pd.read_parquet(data_dir / "stock_daily.parquet", columns=["code", "date", "close"])
    px = px[px["code"] == "0050"].drop_duplicates("date").sort_values("date")
    f = pd.read_parquet(factors)
    f = f[f["code"] == "0050"].set_index("date")["factor"]
    px["factor"] = px["date"].map(f).fillna(1.0)
    cum = np.log(px["factor"]).cumsum()
    px["adj"] = px["close"] * np.exp(cum.iloc[-1] - cum)
    return px.set_index("date")["adj"].reindex(dates).ffill()


def simulate(D: dict, v: Variant, rng: np.random.Generator | None = None):
    """rng 給定時，同日候選股改為隨機排序（檢驗選股順序的路徑依賴）。"""
    cost = COSTS[v.cost]
    dates, O, C, Cf, last = D["dates"], D["O"], D["C"], D["Cf"], D["last"]
    sig, reg, money = D["sig"][v.n_high], D["regime"][v.regime], D["money20"]
    t0 = dates.index(START)
    t_end = D["t_end"]
    cash, equity = 1.0, 1.0
    pos = {}   # col -> dict(entry_t, shares, basis)
    curve, trades = [], []
    skipped_limit = 0
    for t in range(t0, t_end + 1):
        # 1) T+1 開盤進場（訊號來自 t-1）
        free = SLOTS - len(pos)
        if free > 0 and reg[t - 1]:
            cand = np.flatnonzero(sig[t - 1])
            cand = [c for c in cand if c not in pos]
            if rng is None:
                cand.sort(key=lambda c: -np.nan_to_num(money[t - 1, c]))
            else:
                rng.shuffle(cand)
            for c in cand:
                if free == 0:
                    break
                po, pc = O[t, c], C[t - 1, c]
                if not (np.isfinite(po) and np.isfinite(pc) and po > 0):
                    continue
                if po / pc - 1 >= LIMIT_UP:
                    skipped_limit += 1
                    continue
                alloc = min(equity / SLOTS, cash)
                if alloc <= 1e-9:
                    break
                px = po * (1 + cost.slip)
                shares = alloc / (px * (1 + cost.fee))
                cash -= alloc
                pos[c] = dict(entry_t=t, shares=shares, basis=alloc, entry_px=po)
                free -= 1
        # 2) 收盤出場：持滿 H 日，或資料到此為止（下市）
        for c in list(pos):
            p = pos[c]
            if t - p["entry_t"] >= v.hold or t >= last[c] or t == t_end:
                px = Cf[t, c] * (1 - cost.slip)
                proceeds = p["shares"] * px * (1 - cost.fee - cost.tax)
                cash += proceeds
                trades.append(dict(code=D["codes"][c], entry=dates[p["entry_t"]], exit=dates[t],
                                   ret=proceeds / p["basis"] - 1, forced=t < p["entry_t"] + v.hold))
                del pos[c]
        mv = sum(p["shares"] * Cf[t, c] for c, p in pos.items())
        equity = cash + mv
        curve.append((dates[t], equity, mv / equity if equity > 0 else 0.0))
    eq = pd.DataFrame(curve, columns=["date", "equity", "exposure"]).set_index("date")
    return eq, pd.DataFrame(trades), skipped_limit


def events(D: dict, v: Variant, bench: np.ndarray) -> pd.DataFrame:
    """不受 10 檔上限：每個訊號都做（同一檔持有期間不重複），與同期間 0050 比較。"""
    cost = COSTS[v.cost]
    O, C, Cf, last, sig, reg = D["O"], D["C"], D["Cf"], D["last"], D["sig"][v.n_high], D["regime"][v.regime]
    t0, t_end, dates = D["dates"].index(START), D["t_end"], D["dates"]
    out = []
    for c in range(sig.shape[1]):
        ts = np.flatnonzero(sig[t0 - 1:t_end, c]) + t0 - 1
        busy = -1
        for s_ in ts:
            t = s_ + 1
            if t <= busy or not reg[s_]:
                continue
            po, pc = O[t, c], C[s_, c]
            if not (np.isfinite(po) and np.isfinite(pc) and po > 0) or po / pc - 1 >= LIMIT_UP:
                continue
            x = min(t + v.hold, last[c], t_end)
            if x < t:
                continue
            exit_px = Cf[x, c]
            r = exit_px * (1 - cost.slip) * (1 - cost.fee - cost.tax) / (po * (1 + cost.slip) * (1 + cost.fee)) - 1
            b = bench[x] / bench[t - 1] - 1   # 0050 用前一日收盤到出場日收盤近似
            out.append(dict(code=D["codes"][c], entry=dates[t], exit=dates[x], ret=r, bench=b, excess=r - b))
            busy = x
    return pd.DataFrame(out)


def stats(series: pd.Series, exposure: pd.Series | None = None, trades: pd.DataFrame | None = None) -> dict:
    s = series.dropna()
    yrs = (pd.Timestamp(s.index[-1]) - pd.Timestamp(s.index[0])).days / 365.25
    r = s.pct_change().dropna()
    dd = s / s.cummax() - 1
    out = {"CAGR%": (s.iloc[-1] / s.iloc[0]) ** (1 / yrs) * 100 - 100,
           "MDD%": dd.min() * 100,
           "Sharpe": r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else np.nan,
           "Calmar": ((s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1) / abs(dd.min()) if dd.min() < 0 else np.nan}
    if exposure is not None:
        out["平均持股比%"] = exposure.mean() * 100
    if trades is not None and len(trades):
        out["交易數"] = len(trades)
        out["勝率%"] = (trades["ret"] > 0).mean() * 100
        out["每筆平均%"] = trades["ret"].mean() * 100
        w, l = trades.loc[trades.ret > 0, "ret"], trades.loc[trades.ret <= 0, "ret"]
        out["賺賠比"] = w.mean() / -l.mean() if len(l) and len(w) else np.nan
    return out


def yearly(series: pd.Series) -> pd.Series:
    s = series.dropna()
    y = s.groupby(s.index.str[:4]).last()
    prev = y.shift(1)
    prev.iloc[0] = s.iloc[0]
    return (y / prev - 1) * 100


def fmt(df: pd.DataFrame, digits=1) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join([df.index.name or ""] + cols) + " |", "|" + "---|" * (len(cols) + 1)]
    for i, row in df.iterrows():
        cells = []
        for x in row:
            if isinstance(x, (float, np.floating)):
                cells.append("" if not np.isfinite(x) else (f"{x:.2f}" if abs(x) < 10 and digits == 2 else f"{x:.{digits}f}"))
            else:
                cells.append(str(x))
        lines.append("| " + " | ".join([str(i)] + cells) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    D = prepare(args.data, args.factors)
    dates = D["dates"]
    t0 = dates.index(START)
    span = dates[t0:D["t_end"] + 1]
    b50 = benchmark_0050(args.data, args.factors, dates).loc[span]
    tx = D["taiex"].loc[span]

    base = Variant()
    grid = {
        "A 原版不計成本": replace(base, cost="NONE"),
        "B 原版＋一般成本": base,
        "C 原版＋保守成本": replace(base, cost="CONS"),
        "D 穩健版 N=100": replace(base, n_high=100),
        "E 原版＋大盤濾網 MA200": replace(base, regime="MA200"),
        "F 穩健版＋大盤濾網 MA200": replace(base, n_high=100, regime="MA200"),
        "G 原版＋大盤濾網 MA60": replace(base, regime="MA60"),
    }
    rows, curves, ylist, skipped = {}, {}, {}, {}
    for name, v in grid.items():
        eq, tr, sk = simulate(D, v)
        rows[name] = stats(eq["equity"], eq["exposure"], tr)
        curves[name] = eq["equity"]
        ylist[name] = yearly(eq["equity"])
        skipped[name] = sk
        tr.to_csv(args.out / f"trades_{name.split()[0]}.csv", index=False)
    rows["0050 含息"] = stats(b50)
    rows["加權指數（不含息）"] = stats(tx)
    ylist["0050 含息"] = yearly(b50)
    ylist["加權指數"] = yearly(tx)
    main_tbl = pd.DataFrame(rows).T
    main_tbl.index.name = "版本"
    year_tbl = pd.DataFrame(ylist)
    year_tbl.index.name = "年度"

    sens = {}
    for n in (60, 80, 100, 120):
        for h in (10, 20, 40):
            eq, tr, _ = simulate(D, Variant(n_high=n, hold=h))
            s = stats(eq["equity"], eq["exposure"], tr)
            sens[(n, h)] = s
    sens_cagr = pd.DataFrame({f"持有{h}日": {f"N={n}": sens[(n, h)]["CAGR%"] for n in (60, 80, 100, 120)} for h in (10, 20, 40)})
    sens_mdd = pd.DataFrame({f"持有{h}日": {f"N={n}": sens[(n, h)]["MDD%"] for n in (60, 80, 100, 120)} for h in (10, 20, 40)})
    sens_sh = pd.DataFrame({f"持有{h}日": {f"N={n}": sens[(n, h)]["Sharpe"] for n in (60, 80, 100, 120)} for h in (10, 20, 40)})
    for t in (sens_cagr, sens_mdd, sens_sh):
        t.index.name = "新高天數"

    # 路徑依賴：候選股隨機排序 100 次
    mc = {}
    for name, v in (("B 原版＋一般成本", base), ("D 穩健版 N=100", replace(base, n_high=100)),
                    ("E 原版＋大盤濾網 MA200", replace(base, regime="MA200"))):
        res = [stats(simulate(D, v, np.random.default_rng(seed))[0]["equity"]) for seed in range(100)]
        r = pd.DataFrame(res)
        mc[name] = {"CAGR 中位數": r["CAGR%"].median(), "CAGR P10": r["CAGR%"].quantile(.1),
                    "CAGR P90": r["CAGR%"].quantile(.9), "MDD 中位數": r["MDD%"].median(),
                    "MDD 最差 P10": r["MDD%"].quantile(.1), "Sharpe 中位數": r["Sharpe"].median(),
                    "CAGR 贏 0050 的比例%": (r["CAGR%"] > rows["0050 含息"]["CAGR%"]).mean() * 100}
    mc_tbl = pd.DataFrame(mc).T
    mc_tbl.index.name = "版本"

    # 事件層級：全部訊號 vs 同期 0050
    b50_full = benchmark_0050(args.data, args.factors, dates).to_numpy()
    ev_rows = {}
    for name, v in (("N=80 持有20 一般成本", base), ("N=100 持有20 一般成本", replace(base, n_high=100)),
                    ("N=80 持有20 ＋MA200濾網", replace(base, regime="MA200")),
                    ("N=80 持有40 一般成本", replace(base, hold=40))):
        ev = events(D, v, b50_full)
        ev.to_csv(args.out / f"events_{name.split()[0]}_{v.hold}_{v.regime}.csv", index=False)
        yr = ev.groupby(ev["entry"].str[:4])["excess"].mean() * 100
        ev_rows[name] = {"訊號數": len(ev), "勝率%": (ev.ret > 0).mean() * 100, "每筆平均%": ev.ret.mean() * 100,
                         "每筆中位數%": ev.ret.median() * 100, "同期0050%": ev.bench.mean() * 100,
                         "超額平均%": ev.excess.mean() * 100, "超額中位數%": ev.excess.median() * 100,
                         "超額>0 年數": f"{(yr > 0).sum()}/{len(yr)}"}
    ev_tbl = pd.DataFrame(ev_rows).T
    ev_tbl.index.name = "版本"
    ev80 = events(D, base, b50_full)
    ev_year = pd.DataFrame({"訊號數": ev80.groupby(ev80.entry.str[:4]).size(),
                            "每筆平均%": ev80.groupby(ev80.entry.str[:4]).ret.mean() * 100,
                            "同期0050%": ev80.groupby(ev80.entry.str[:4]).bench.mean() * 100,
                            "超額平均%": ev80.groupby(ev80.entry.str[:4]).excess.mean() * 100})
    ev_year.index.name = "年度"

    pd.DataFrame(curves).assign(**{"0050": b50 / b50.iloc[0], "TAIEX": tx / tx.iloc[0]}).to_csv(args.out / "equity_curves.csv")
    (args.out / "tables.json").write_text(json.dumps({
        "main": main_tbl.round(3).to_dict(), "yearly": year_tbl.round(2).to_dict(),
        "sens_cagr": sens_cagr.round(2).to_dict(), "sens_mdd": sens_mdd.round(2).to_dict(),
        "sens_sharpe": sens_sh.round(3).to_dict(), "skipped_limit_up": skipped,
        "monte_carlo": mc_tbl.round(2).to_dict(), "events": ev_tbl.to_dict(), "events_yearly": ev_year.round(2).to_dict(),
        "period": [span[0], span[-1]]}, ensure_ascii=False, indent=1))
    print(f"期間 {span[0]} ~ {span[-1]}\n")
    print(fmt(main_tbl, 2), "\n")
    print(fmt(year_tbl), "\n")
    print("CAGR%\n" + fmt(sens_cagr), "\n")
    print("MDD%\n" + fmt(sens_mdd), "\n")
    print("Sharpe\n" + fmt(sens_sh, 2), "\n")
    print("隨機選股順序 100 次\n" + fmt(mc_tbl), "\n")
    print("事件層級（全部訊號）\n" + fmt(ev_tbl, 2), "\n")
    print("事件層級逐年（N=80 持有20）\n" + fmt(ev_year, 2), "\n")
    print("漲停開盤買不到而略過：", skipped)


if __name__ == "__main__":
    main()
