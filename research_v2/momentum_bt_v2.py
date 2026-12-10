"""動能突破 × R1C1 過濾條件 投組回測 v2。

延續 momentum_bt（v1）：同一份 V2 資料、同一套投組規則（10 檔、每檔前一日權益 1/10、一般成本），基準 0050 含息。
新增：
  - R1C1 的三個條件（定義與影子掃描相同，取自 research_v2.mainline.features）：
      位階 pos252 > 80、EMA20 乖離 5～10%（左開右閉）、EMA20 五日上升 > 2%
  - 進場過濾「T+1 開盤 ≤ T 收盤才買」（不符合就放棄這個訊號）
  - R1C1 出場：停損 −10%／停利 +20%／最長 40 日（跳空穿越以開盤價成交；同一天都碰到先算停損）
  - 原版 R1C1（爆量紅 K 事件＋上述條件）與「R1C1 ∩ 動能」作為對照
檢驗：同日候選隨機排序 100 次；事件層級（全部訊號、同股不重疊）對同期 0050 的超額；分 2017–2022／2023–2026 兩段。
注意：R1C1 的條件是看過 2017–2026 全部資料（含保留期）才挑出來的，本回測全部屬於樣本內。
用法：python -m research_v2.momentum_bt_v2 --data V2_ARTIFACT_DIR --out DIR
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.events import build_events, load_panel
from research_v2.mainline.features import pit_adjusted, stock_features
from research_v2.momentum_bt import COSTS, LIMIT_UP, MIN_VOL5, SLOTS, START, benchmark_0050, fmt, stats, yearly

MC_RUNS = 100


@dataclass(frozen=True)
class Spec:
    signal: str               # prepare() 產生的訊號名稱
    open_le_close: bool = False
    exit: str = "H20"         # H20／H40／R1C1（−10%／+20%／40 日）
    cost: str = "MAIN"


def prepare(data_dir: Path, factors: Path):
    panel, cal = load_panel(data_dir, factors)
    a = pit_adjusted(panel)
    dates = cal

    def wide(col):
        return a.pivot(index="date", columns="code", values=col).reindex(dates)

    C, O, H, L = wide("a_close"), wide("a_open"), wide("a_high"), wide("a_low")
    V, M = wide("volume").astype(float), wide("money").astype(float)
    codes = list(C.columns)
    first = C.apply(lambda s: s.first_valid_index())
    last = C.apply(lambda s: s.last_valid_index())
    pos = pd.Series(range(len(dates)), index=dates)
    fi, li = first.map(pos).to_numpy(), last.map(pos).to_numpy()
    rows = np.arange(len(dates))[:, None]
    alive = (rows >= fi[None, :]) & (rows <= li[None, :])
    Cf = C.ffill().where(alive)

    ma = {n: Cf.rolling(n, min_periods=n).mean() for n in (50, 100, 200)}
    trend = (ma[50] > ma[100]) & (ma[100] > ma[200]) & (Cf > ma[50]) & C.notna()
    liquid = V.fillna(0).rolling(5, min_periods=5).mean().shift(1) >= MIN_VOL5
    mom = (trend & liquid & (Cf >= Cf.rolling(80, min_periods=80).max()))

    # R1C1 三條件：與 features._bar_level 相同定義（EMA 用 a_close_ff、span 20、adjust=False）
    ema20 = wide("ema20")
    dev = (Cf / ema20 - 1) * 100
    slope5 = (ema20 / ema20.shift(5) - 1) * 100
    hi252 = H.rolling(252, min_periods=126).max()
    lo252 = L.rolling(252, min_periods=126).min()
    pos252 = ((Cf - lo252) / (hi252 - lo252) * 100).clip(0, 100)
    dev_ok = (dev > 5) & (dev <= 10)
    r1_filters = (pos252 > 80) & dev_ok & (slope5 > 2)

    # 原版 R1C1：研究用的爆量紅 K 事件（流動性、乾淨、暖機 252、20 日內第一次）＋同一套特徵
    ev = build_events(panel, cal)
    ev = ev[ev["liquid"] & ev["clean"] & ev["warm252"] & ev["first_in_20d"]].reset_index(drop=True)
    f = stock_features(a, ev)
    hit = f[(f["pos252_t"] > 80) & (f["dev_ema20_t"] > 5) & (f["dev_ema20_t"] <= 10) & (f["ema20_slope5_t"] > 2)]
    r1 = pd.DataFrame(False, index=dates, columns=codes)
    for d, c in zip(hit["date"], hit["code"]):
        if d in r1.index and c in r1.columns:
            r1.at[d, c] = True

    sig = {
        "MOM": mom,
        "MOM+乖離": mom & dev_ok,
        "MOM+R1濾網": mom & r1_filters,
        "R1C1": r1,
        "R1C1∩MOM": r1 & mom,
    }
    return dict(dates=dates, codes=codes, O=O.to_numpy(), H=H.to_numpy(), L=L.to_numpy(), C=C.to_numpy(),
                Cf=Cf.to_numpy(), last=li, t_end=int(np.nanmax(li)),
                money20=M.fillna(0).rolling(20, min_periods=20).mean().to_numpy(),
                sig={k: v.fillna(False).to_numpy(bool) for k, v in sig.items()},
                diag={"pos252>80 且 乖離 5～10% 且 斜率>2 的動能訊號比例%":
                      float((mom & r1_filters).to_numpy().sum() / max(mom.to_numpy().sum(), 1) * 100)})


def _entry_ok(D, s: Spec, t, c):
    po, pc = D["O"][t, c], D["C"][t - 1, c]
    if not (np.isfinite(po) and np.isfinite(pc) and po > 0):
        return None
    if po / pc - 1 >= LIMIT_UP:
        return None
    if s.open_le_close and po > pc:
        return None
    return po


def _exit_check(D, s: Spec, t, c, entry_t, entry_px):
    """回傳出場價（含跳空）或 None。"""
    k = t - entry_t
    O, H, L, Cf, last, t_end = D["O"], D["H"], D["L"], D["Cf"], D["last"], D["t_end"]
    if s.exit == "R1C1":
        stop, target = entry_px * 0.9, entry_px * 1.2
        o, h, l = O[t, c], H[t, c], L[t, c]
        if np.isfinite(o) and np.isfinite(h) and np.isfinite(l):
            if k >= 1 and o <= stop:
                return o
            if k >= 1 and o >= target:
                return o
            if l <= stop:
                return stop
            if h >= target:
                return target
        if k >= 40:
            return Cf[t, c]
    else:
        if k >= (20 if s.exit == "H20" else 40):
            return Cf[t, c]
    if t >= last[c] or t == t_end:
        return Cf[t, c]
    return None


def simulate(D, s: Spec, rng=None):
    cost = COSTS[s.cost]
    dates, Cf, money, sig = D["dates"], D["Cf"], D["money20"], D["sig"][s.signal]
    t0, t_end = dates.index(START), D["t_end"]
    cash = equity = 1.0
    pos, curve, trades = {}, [], []
    for t in range(t0, t_end + 1):
        free = SLOTS - len(pos)
        if free > 0:
            cand = [c for c in np.flatnonzero(sig[t - 1]) if c not in pos]
            if rng is None:
                cand.sort(key=lambda c: -np.nan_to_num(money[t - 1, c]))
            else:
                rng.shuffle(cand)
            for c in cand:
                if free == 0:
                    break
                po = _entry_ok(D, s, t, c)
                if po is None:
                    continue
                alloc = min(equity / SLOTS, cash)
                if alloc <= 1e-9:
                    break
                shares = alloc / (po * (1 + cost.slip) * (1 + cost.fee))
                cash -= alloc
                pos[c] = dict(entry_t=t, shares=shares, basis=alloc, px=po)
                free -= 1
        for c in list(pos):
            p = pos[c]
            x = _exit_check(D, s, t, c, p["entry_t"], p["px"])
            if x is None:
                continue
            proceeds = p["shares"] * x * (1 - cost.slip) * (1 - cost.fee - cost.tax)
            cash += proceeds
            trades.append(dict(code=D["codes"][c], entry=dates[p["entry_t"]], exit=dates[t], ret=proceeds / p["basis"] - 1))
            del pos[c]
        mv = sum(p["shares"] * Cf[t, c] for c, p in pos.items())
        equity = cash + mv
        curve.append((dates[t], equity, mv / equity if equity > 0 else 0.0))
    eq = pd.DataFrame(curve, columns=["date", "equity", "exposure"]).set_index("date")
    return eq, pd.DataFrame(trades)


def events(D, s: Spec, bench: np.ndarray) -> pd.DataFrame:
    """全部訊號都做（同股持有中不重複），與「進場前一日收盤→出場日收盤」的 0050 比較。"""
    cost = COSTS[s.cost]
    dates, sig = D["dates"], D["sig"][s.signal]
    t0, t_end = dates.index(START), D["t_end"]
    out = []
    for c in range(sig.shape[1]):
        busy = -1
        for s_ in np.flatnonzero(sig[t0 - 1:t_end, c]) + t0 - 1:
            t = s_ + 1
            if t <= busy:
                continue
            po = _entry_ok(D, s, t, c)
            if po is None:
                continue
            x_t, x_px = None, None
            for tt in range(t, t_end + 1):
                x_px = _exit_check(D, s, tt, c, t, po)
                if x_px is not None:
                    x_t = tt
                    break
            if x_t is None:
                continue
            r = x_px * (1 - cost.slip) * (1 - cost.fee - cost.tax) / (po * (1 + cost.slip) * (1 + cost.fee)) - 1
            b = bench[x_t] / bench[t - 1] - 1
            out.append(dict(code=D["codes"][c], entry=dates[t], exit=dates[x_t], days=x_t - t, ret=r, bench=b, excess=r - b))
            busy = x_t
    return pd.DataFrame(out)


def ev_summary(ev: pd.DataFrame) -> dict:
    if ev.empty:
        return {"訊號數": 0}
    yr = ev.groupby(ev["entry"].str[:4])["excess"].mean()
    early, late = ev[ev.entry < "2023"], ev[ev.entry >= "2023"]
    return {"訊號數": len(ev), "平均持有日": ev["days"].mean(), "勝率%": (ev.ret > 0).mean() * 100,
            "每筆平均%": ev.ret.mean() * 100, "同期0050%": ev.bench.mean() * 100,
            "超額平均%": ev.excess.mean() * 100, "超額中位數%": ev.excess.median() * 100,
            "超額>0 年數": f"{(yr > 0).sum()}/{len(yr)}",
            "超額平均% 2017-22": early.excess.mean() * 100 if len(early) else np.nan,
            "超額平均% 2023-26": late.excess.mean() * 100 if len(late) else np.nan}


SPECS = {
    "M0 動能（v1 原版）": Spec("MOM"),
    "M1 動能＋乖離5～10%": Spec("MOM+乖離"),
    "M2 動能＋乖離＋開盤≤前收": Spec("MOM+乖離", open_le_close=True),
    "M3 動能＋R1三條件＋開盤≤前收": Spec("MOM+R1濾網", open_le_close=True),
    "M4 = M3＋R1C1出場": Spec("MOM+R1濾網", open_le_close=True, exit="R1C1"),
    "M5 = M3＋持有40日": Spec("MOM+R1濾網", open_le_close=True, exit="H40"),
    "R1 原版R1C1（爆量紅K）": Spec("R1C1", open_le_close=True, exit="R1C1"),
    "R2 R1C1∩動能": Spec("R1C1∩MOM", open_le_close=True, exit="R1C1"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    D = prepare(args.data, args.factors)
    dates = D["dates"]
    span = dates[dates.index(START):D["t_end"] + 1]
    b50_full = benchmark_0050(args.data, args.factors, dates)
    b50 = b50_full.loc[span]
    b50_stats = stats(b50)

    main_rows, mc_rows, ev_rows, years, curves = {}, {}, {}, {}, {}
    for name, s in SPECS.items():
        eq, tr = simulate(D, s)
        main_rows[name] = stats(eq["equity"], eq["exposure"], tr)
        years[name] = yearly(eq["equity"])
        curves[name] = eq["equity"]
        tr.to_csv(args.out / f"trades_{name.split()[0]}.csv", index=False)
        runs = pd.DataFrame([stats(simulate(D, s, np.random.default_rng(k))[0]["equity"]) for k in range(MC_RUNS)])
        mc_rows[name] = {"年化中位數%": runs["CAGR%"].median(), "年化P10": runs["CAGR%"].quantile(.1),
                         "年化P90": runs["CAGR%"].quantile(.9), "回撤中位數%": runs["MDD%"].median(),
                         "Sharpe中位數": runs["Sharpe"].median(),
                         "Sharpe贏0050比例%": (runs["Sharpe"] > b50_stats["Sharpe"]).mean() * 100,
                         "年化贏0050比例%": (runs["CAGR%"] > b50_stats["CAGR%"]).mean() * 100}
        ev = events(D, s, b50_full.to_numpy())
        ev.to_csv(args.out / f"events_{name.split()[0]}.csv", index=False)
        ev_rows[name] = ev_summary(ev)
        print("done", name, flush=True)
    main_rows["0050 含息"] = b50_stats
    years["0050 含息"] = yearly(b50)
    T = {k: pd.DataFrame(v).T for k, v in (("main", main_rows), ("mc", mc_rows), ("events", ev_rows))}
    T["yearly"] = pd.DataFrame(years)
    for k, t in T.items():
        t.index.name = "年度" if k == "yearly" else "版本"
    pd.DataFrame(curves).assign(**{"0050": b50 / b50.iloc[0]}).to_csv(args.out / "equity_curves.csv")
    (args.out / "tables.json").write_text(json.dumps(
        {k: v.round(3).astype(object).where(v.notna(), None).to_dict() for k, v in T.items()} | {"diag": D["diag"]},
        ensure_ascii=False, indent=1, default=str))
    print(f"期間 {span[0]} ~ {span[-1]}", D["diag"])
    print("\n投組（成交值排序）\n" + fmt(T["main"], 2))
    print("\n隨機排序 100 次\n" + fmt(T["mc"], 2))
    print("\n事件層級\n" + fmt(T["events"], 2))
    print("\n逐年\n" + fmt(T["yearly"]))


if __name__ == "__main__":
    main()
