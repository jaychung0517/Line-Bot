"""結算日雙買回測(第一版,只用日資料 + 5 秒指數)。

策略:到期日 09:15 買進價平 Call + Put(履約價取最接近 09:15 加權指數的 50 點整數),
     抱到結算,以期交所官方最後結算價計算到期價值。

進場價(09:15 雙買成本)沒有免費歷史資料,用推算:
    1. 取前一晚夜盤收盤(約 05:00,已反映美股收盤)到期合約的價外選擇權,
       以 Bachelier 模型反推「到結算為止的點數標準差」s_night
    2. 09:15 的 s = s_night × k,k 用期交所近 30 天逐筆成交校正(calibrate.py)
    3. 成本 = Bachelier 雙買價格(F = 09:15 指數, K, s)
夜盤 2017-05 才開始,所以樣本從 2017-05 起。

用法:
    python research_straddle/backtest_straddle.py                 # 跑全部(資料有快取)
    python research_straddle/backtest_straddle.py --k 0.9         # 指定校正係數
    python research_straddle/backtest_straddle.py --selftest
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
START = pd.Timestamp("2017-05-16")
TRAIN_END = pd.Timestamp("2021-12-31")


# ---------------------------------------------------------------- Bachelier
def bach_call(F, K, s):
    if s <= 0:
        return max(F - K, 0.0)
    d = (F - K) / s
    return (F - K) * norm.cdf(d) + s * norm.pdf(d)


def bach_put(F, K, s):
    return bach_call(F, K, s) - (F - K)


def bach_straddle(F, K, s):
    return bach_call(F, K, s) + bach_put(F, K, s)


def implied_s(price, F, K, cp):
    intrinsic = max(F - K, 0) if cp == "call" else max(K - F, 0)
    if price <= intrinsic + 0.05:
        return np.nan
    f = (lambda s: bach_call(F, K, s) - price) if cp == "call" else (lambda s: bach_put(F, K, s) - price)
    try:
        return brentq(f, 1e-6, 20000)
    except ValueError:
        return np.nan


def night_vol(opt: pd.DataFrame, contract: str, session: str = "after_market"):
    """回傳 (F, s):夜盤收盤時的遠期價與到結算的點數標準差。"""
    o = opt[(opt["contract_date"].str.strip() == contract) & (opt["trading_session"] == session)]
    o = o[(o["volume"] > 0) & (o["close"] > 0)]
    if o.empty:
        return np.nan, np.nan, 0
    p = o.pivot_table(index="strike_price", columns="call_put", values=["close", "volume"], aggfunc="last").dropna()
    if p.empty:
        return np.nan, np.nan, 0
    # 遠期價:成交量最大的幾個履約價,用 K + C − P 取中位數
    p["both"] = p[("volume", "call")].clip(upper=p[("volume", "put")])
    top = p.sort_values("both", ascending=False).head(5)
    F = float(np.median(top.index + top[("close", "call")] - top[("close", "put")]))
    rows = []
    for K, r in p.iterrows():
        if abs(K - F) > 0.03 * F:
            continue
        cp = "call" if K >= F else "put"  # 只用價外(含價平)
        s = implied_s(float(r[("close", cp)]), F, K, cp)
        if not np.isnan(s):
            rows.append((s, float(r[("volume", cp)])))
    if len(rows) < 3:
        return F, np.nan, len(rows)
    s_arr, w = np.array(rows).T
    order = np.argsort(s_arr)
    cw = np.cumsum(w[order]) / w.sum()
    s_med = float(s_arr[order][np.searchsorted(cw, 0.5)])  # 成交量加權中位數
    return F, s_med, len(rows)


# ---------------------------------------------------------------- 事件表
def build_events(refresh_cost=False) -> pd.DataFrame:
    f = HERE / "cache" / "events.pkl"
    if f.exists() and not refresh_cost:
        cached = pd.read_pickle(f)
    else:
        cached = pd.DataFrame()
    ex = data.expiries(2017, pd.Timestamp.today().year)
    ex = ex[ex["date"] >= START].reset_index(drop=True)
    done = set(cached["date"]) if len(cached) else set()
    rows = [] if cached.empty else cached.to_dict("records")
    for i, r in ex.iterrows():
        if r["date"] in done:
            continue
        print(f"[{i + 1}/{len(ex)}] {r['date']:%Y-%m-%d} {r['contract']}")
        opt = data.option_day(r["date"])
        if opt.empty:
            continue
        F, s, n = night_vol(opt, r["contract"])
        idx = data.index_5s(r["date"])
        s0915 = float(idx.get("09:15:00", np.nan)) if len(idx) else np.nan
        strikes = sorted(set(opt.loc[opt["contract_date"].str.strip() == r["contract"], "strike_price"]))
        rows.append(dict(date=r["date"], contract=r["contract"], kind=r["kind"], fsp=r["fsp"],
                         F_night=F, s_night=s, n_iv=n, idx0915=s0915,
                         idx_open=float(idx.get("09:00:00", np.nan)) if len(idx) else np.nan,
                         strikes=strikes))
        pd.DataFrame(rows).to_pickle(f)  # 每筆都存,中斷可續跑
    ev = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    return ev


def add_features(ev: pd.DataFrame) -> pd.DataFrame:
    tx = data.taiex_daily()
    nq, sox, vix = data.us_daily("^IXIC"), data.us_daily("SOXX"), data.us_daily("^VIX")
    ev = ev.copy()
    prev_close, rv5 = [], []
    rng = (tx["max"] - tx["min"]) / tx["close"].shift(1)
    for d in ev["date"]:
        past = tx.loc[: d - pd.Timedelta(days=1)]
        prev_close.append(past["close"].iloc[-1] if len(past) else np.nan)
        rv5.append(rng.loc[: d - pd.Timedelta(days=1)].tail(5).mean())
    ev["prev_close"] = prev_close
    ev["rv5_range"] = rv5  # 前 5 日平均振幅(%)

    def last_us(s: pd.Series, d):
        # 台灣 d 日早上看得到的最後一個美股收盤 = 美國日期 < d
        x = s.loc[: d - pd.Timedelta(days=1)]
        return x.iloc[-1] / x.iloc[-2] - 1 if len(x) > 1 else np.nan

    ev["nq_ret"] = [last_us(nq, d) for d in ev["date"]]
    ev["sox_ret"] = [last_us(sox, d) for d in ev["date"]]
    ev["vix"] = [vix.loc[: d - pd.Timedelta(days=1)].iloc[-1] for d in ev["date"]]
    ev["night_move"] = ev["F_night"] / ev["prev_close"] - 1
    ev["gap0915"] = ev["idx0915"] / ev["prev_close"] - 1
    ev["weekday"] = ev["date"].dt.day_name().str[:3]
    return ev


def price(ev: pd.DataFrame, k: float, fee_ntd: float, slip_pts: float) -> pd.DataFrame:
    ev = ev.copy()
    K, cost, pay = [], [], []
    for r in ev.itertuples():
        if np.isnan(r.idx0915) or np.isnan(r.s_night) or not r.strikes:
            K.append(np.nan); cost.append(np.nan); pay.append(np.nan)
            continue
        kk = min(r.strikes, key=lambda x: abs(x - r.idx0915))
        c = bach_straddle(r.idx0915, kk, k * r.s_night)
        K.append(kk); cost.append(c); pay.append(abs(r.fsp - kk))
    ev["K"], ev["cost"], ev["payoff"] = K, cost, pay
    # 交易成本(點):手續費 買 2 口 + 結算 2 口;期交稅 = 權利金 0.1%;結算稅 十萬分之 2;滑價每腳 slip_pts
    fees = 4 * fee_ntd / 50 + ev["cost"] * 0.001 + ev["fsp"] * 0.00002 + 2 * slip_pts
    ev["fees"] = fees
    ev["pnl_pts"] = ev["payoff"] - ev["cost"] - fees
    ev["ret"] = ev["pnl_pts"] / (ev["cost"] + 2 * slip_pts)
    ev["implied_move"] = ev["cost"] / ev["idx0915"]
    ev["realized_move"] = (ev["fsp"] - ev["idx0915"]).abs() / ev["idx0915"]
    ev["cheap"] = ev["rv5_range"] / ev["implied_move"]  # 近期振幅 ÷ 今天權利金隱含的波動
    return ev


# ---------------------------------------------------------------- 統計
def stats(x: pd.Series) -> dict:
    x = x.dropna()
    n = len(x)
    if n < 2:
        return dict(n=n, mean=np.nan, median=np.nan, win=np.nan, t=np.nan, total=np.nan, maxdd=np.nan, maxlose=np.nan)
    eq = x.cumsum()
    dd = (eq - eq.cummax()).min()
    lose = (x <= 0).astype(int)
    streak = lose.groupby((lose != lose.shift()).cumsum()).cumsum().max()
    return dict(n=n, mean=x.mean(), median=x.median(), win=(x > 0).mean(),
                t=x.mean() / (x.std(ddof=1) / math.sqrt(n)), total=x.sum(), maxdd=dd, maxlose=int(streak))


def bucket_table(ev: pd.DataFrame, col: str, label: str, q=(0, 1 / 3, 2 / 3, 1), absval=True) -> list[dict]:
    """用訓練期分位數切組,分別看訓練期與驗證期的報酬。"""
    x = ev[col].abs() if absval else ev[col]
    train = ev["date"] <= TRAIN_END
    edges = x[train].quantile(list(q)).to_numpy().copy()
    edges[0], edges[-1] = -np.inf, np.inf
    grp = pd.cut(x, edges, labels=[f"低", "中", "高"][: len(edges) - 1] if len(edges) == 4 else None)
    rows = []
    for g in grp.cat.categories:
        for name, mask in (("訓練 2017–2021", train), ("驗證 2022–", ~train)):
            s = stats(ev.loc[(grp == g) & mask, "pnl_pts"])
            r = stats(ev.loc[(grp == g) & mask, "ret"])
            rows.append(dict(cond=label, grp=g, period=name, n=s["n"], pts=s["mean"], ret=r["mean"],
                             med=r["median"], win=s["win"], t=s["t"]))
    return rows


def fmt(v, kind="num"):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    if kind == "pct":
        return f"{v * 100:+.1f}%"
    if kind == "rate":
        return f"{v * 100:.0f}%"
    if kind == "int":
        return f"{v:,.0f}"
    return f"{v:+.1f}" if kind == "pts" else f"{v:.2f}"


def table(rows, cols):
    h = "| " + " | ".join(c[1] for c in cols) + " |\n|" + "---|" * len(cols) + "\n"
    return h + "".join("| " + " | ".join(fmt(r.get(c[0]), c[2]) if len(c) > 2 else str(r.get(c[0], ""))
                                          for c in cols) + " |\n" for r in rows)


def report(ev: pd.DataFrame, args) -> str:
    ok = ev.dropna(subset=["pnl_pts"])
    L = ["# 結算日雙買回測(第一版)\n"]
    L.append(f"樣本:{ok['date'].min():%Y-%m-%d} ~ {ok['date'].max():%Y-%m-%d},共 {len(ok)} 個到期日。"
             f"進場 09:15 價平雙買、抱到結算。校正係數 k = {args.k:.3f},手續費每口單邊 {args.fee} 元,滑價每腳 {args.slip} 點。\n")
    rows = []
    for lab, m in (("全部", ok.index == ok.index), ("月選(週三)", ok["kind"] == "month"),
                   ("週選(週三)", ok["kind"] == "wed"), ("週選(週五)", ok["kind"] == "fri"),
                   ("訓練 2017–2021", ok["date"] <= TRAIN_END), ("驗證 2022–", ok["date"] > TRAIN_END),
                   ("2026-10 之後", ok["date"] >= "2026-10-01")):
        s, r = stats(ok.loc[m, "pnl_pts"]), stats(ok.loc[m, "ret"])
        rows.append(dict(lab=lab, n=s["n"], cost=ok.loc[m, "cost"].mean(), pts=s["mean"], ret=r["mean"],
                         med=r["median"], win=s["win"], t=s["t"], maxdd=s["maxdd"], ml=s["maxlose"]))
    L.append("## 無條件雙買(每次 1 組)\n")
    L.append(table(rows, [("lab", "分組"), ("n", "次數", "int"), ("cost", "平均成本(點)", "int"),
                          ("pts", "平均損益(點)", "pts"), ("ret", "平均報酬率", "pct"), ("med", "中位數報酬率", "pct"),
                          ("win", "勝率", "rate"), ("t", "t 值", "num"), ("maxdd", "最大回撤(點)", "int"), ("ml", "最長連虧", "int")]))
    L.append("\n## 各年度:權利金隱含的波動 vs 實際波動\n")
    L.append("雙買是否賺錢,取決於「09:15 到結算的實際漲跌幅」是否大於「雙買成本 ÷ 指數」。\n")
    rows = []
    for y, g in ok.groupby(ok["date"].dt.year):
        rows.append(dict(y=str(y), n=len(g), im=g["implied_move"].mean(), rm=g["realized_move"].mean(),
                         ret=g["ret"].mean(), win=(g["pnl_pts"] > 0).mean()))
    L.append(table(rows, [("y", "年"), ("n", "次數", "int"), ("im", "成本 ÷ 指數", "pct"), ("rm", "實際漲跌幅", "pct"),
                          ("ret", "平均報酬率", "pct"), ("win", "勝率", "rate")]))
    L.append("\n## 進場價係數 k 的敏感度(k 越小代表進場價越便宜)\n")
    rows = []
    for kk in (0.65, 0.7, 0.75, 0.8, args.k, 0.9, 1.0):
        e = price(ev, kk, args.fee, args.slip).dropna(subset=["pnl_pts"])
        tr = e["date"] <= TRAIN_END
        rows.append(dict(k=f"{kk:.3f}", a=e["ret"].mean(), tr=e.loc[tr, "ret"].mean(), te=e.loc[~tr, "ret"].mean(),
                         rec=e.loc[e["date"] >= "2026-10-01", "ret"].mean(), win=(e["pnl_pts"] > 0).mean()))
    L.append(table(rows, [("k", "k"), ("a", "全部", "pct"), ("tr", "訓練", "pct"), ("te", "驗證", "pct"),
                          ("rec", "2026-10 後", "pct"), ("win", "勝率", "rate")]))
    L.append("\n## 條件化:依事前可得的條件分三組(分界用訓練期的三分位數)\n")
    rows = []
    for col, lab, absval in (("nq_ret", "前晚那斯達克漲跌幅(絕對值)", True), ("sox_ret", "前晚費半ETF漲跌幅(絕對值)", True),
                             ("night_move", "夜盤漲跌(絕對值)", True), ("gap0915", "09:15 相對昨收(絕對值)", True),
                             ("vix", "VIX", False), ("implied_move", "雙買成本 ÷ 指數", False),
                             ("rv5_range", "前 5 日平均振幅", False), ("cheap", "前5日振幅 ÷ 雙買成本(越高越便宜)", False)):
        rows += bucket_table(ok, col, lab, absval=absval)
    L.append(table(rows, [("cond", "條件"), ("grp", "組"), ("period", "期間"), ("n", "次數", "int"),
                          ("pts", "平均損益(點)", "pts"), ("ret", "平均報酬率", "pct"), ("med", "中位數", "pct"),
                          ("win", "勝率", "rate"), ("t", "t", "num")]))
    L.append("\n## 最近的到期日明細\n")
    rows = ok.tail(20).to_dict("records")
    for r in rows:
        r["d"] = f"{r['date']:%m/%d} {r['kind']}"
    L.append(table(rows, [("d", "日期"), ("idx0915", "09:15 指數", "int"), ("K", "履約價", "int"), ("cost", "估計成本", "int"),
                          ("fsp", "結算價", "int"), ("payoff", "到期價值", "int"), ("pnl_pts", "損益(點)", "pts"),
                          ("nq_ret", "前晚那指", "pct"), ("night_move", "夜盤", "pct")]))
    L.append("\n## 說明\n")
    L.append("- 成本是推算值(夜盤收盤反推波動 × 校正係數 k),不是實際成交價;k 的校正結果見 calibration.md。")
    L.append("- 最後結算價用期交所官方公告。損益未計保證金與資金成本(買方不需保證金)。")
    L.append("- 報酬率 = 損益 ÷ (成本 + 滑價),是「每投入 1 元權利金」的報酬。")
    return "\n".join(L) + "\n"


def selftest():
    F, K = 42000.0, 42000.0
    s = 500.0
    c, p = bach_call(F, K, s), bach_put(F, K, s)
    assert abs(c - p) < 1e-9 and abs(c + p - 2 * s * norm.pdf(0)) < 1e-9
    assert abs(implied_s(c, F, K, "call") - s) < 1e-6
    assert abs(implied_s(bach_put(F, 41800, s), F, 41800, "put") - s) < 1e-6
    opt = pd.DataFrame([dict(contract_date="X", trading_session="after_market", strike_price=k, call_put=cp,
                             close=(bach_call if cp == "call" else bach_put)(F, k, s), volume=100)
                        for k in range(41500, 42550, 50) for cp in ("call", "put")])
    F2, s2, n = night_vol(opt, "X")
    assert abs(F2 - F) < 1e-6 and abs(s2 - s) < 1e-3, (F2, s2)
    print("SELFTEST OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=float, default=None, help="09:15 波動 ÷ 夜盤波動,預設讀 calibration.json")
    ap.add_argument("--fee", type=float, default=25, help="手續費每口單邊(元)")
    ap.add_argument("--slip", type=float, default=3, help="滑價每腳(點)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        sys.exit()
    if a.k is None:
        cj = HERE / "results" / "calibration.json"
        a.k = float(pd.read_json(cj, typ="series")["k"]) if cj.exists() else 0.9
    ev = add_features(build_events())
    ev = price(ev, a.k, a.fee, a.slip)
    OUT.mkdir(exist_ok=True)
    ev.drop(columns=["strikes"]).to_csv(OUT / "events.csv", index=False, encoding="utf-8-sig")
    rep = report(ev.assign(strikes=ev["strikes"]), a)
    (OUT / "report.md").write_text(rep, encoding="utf-8")
    print(rep[:3000])
