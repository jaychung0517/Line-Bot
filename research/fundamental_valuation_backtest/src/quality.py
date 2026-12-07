"""資料品質報告（步驟 3）：缺值、異常值、可使用日分布、季／月營收對帳、公司行動核對、股票池來源、存活者偏差。

  python -m research.fundamental_valuation_backtest.src.quality --panel PANEL_DIR
輸出 results/data_quality/：data_quality_report.md 與明細 CSV。
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from . import corporate, pit, universe
from . import features as F
from .fetch import ROOT, load_config

OUT = ROOT / "results" / "data_quality"


def pct(x):
    return f"{x:.1%}" if pd.notna(x) else "—"


def revenue_reconciliation(panel) -> pd.DataFrame:
    inc, mr = panel["income"], panel["month_revenue"].copy()
    q = inc[inc["type"] == "Revenue"][["stock_id", "date", "value"]].copy()
    q["date"] = pd.to_datetime(q["date"])
    mr["q"] = pd.to_datetime(dict(year=mr["revenue_year"], month=mr["revenue_month"], day=1)).dt.to_period("Q") \
        .dt.end_time.dt.normalize()
    ms = mr.groupby(["stock_id", "q"]).agg(rev_m=("revenue", "sum"), n=("revenue", "size")).reset_index()
    m = q.merge(ms, left_on=["stock_id", "date"], right_on=["stock_id", "q"])
    m = m[(m["n"] == 3) & (m["rev_m"] > 0)]
    m["diff"] = m["value"] / m["rev_m"] - 1
    m["era"] = np.where(m["date"] >= pd.Timestamp("2013-01-01"), "IFRS", "舊制")
    return m[["stock_id", "date", "era", "value", "rev_m", "diff"]]


def corporate_crosscheck(panel, events: pd.DataFrame) -> pd.DataFrame:
    """官方「事件前收盤價」vs 我們的股價：事件日前最後一筆收盤。"""
    px = panel["price"][["stock_id", "date", "close"]].copy()
    px["date"] = pd.to_datetime(px["date"])
    px = px[px["close"] > 0].sort_values("date")
    ev = events.copy()
    ev["date"] = pd.to_datetime(ev["date"])
    ev = ev.sort_values("date")
    ev["prior"] = ev["date"] - pd.Timedelta(days=1)
    m = pd.merge_asof(ev.sort_values("prior"), px.rename(columns={"date": "px_date"}).sort_values("px_date"),
                      left_on="prior", right_on="px_date", by="stock_id", direction="backward")
    m["in_data"] = m["px_date"].notna()
    m["match"] = (m["close"] - m["prev_close"]).abs() <= np.maximum(0.011, 0.0005 * m["prev_close"])
    return m


def report(panel_dir: Path, cfg: dict) -> str:
    panel = pit.load_panel(panel_dir)
    off = panel_dir / "official"
    off = off if off.is_dir() else None
    OUT.mkdir(parents=True, exist_ok=True)
    L = ["# 資料品質報告", "", f"面板：`{panel_dir.name}`；資料終點 {cfg['fetch']['end_date']}", ""]

    # ---------- 抓取狀態
    man = pd.read_csv(panel_dir / "manifest.csv") if (panel_dir / "manifest.csv").is_file() else pd.DataFrame()
    if len(man):
        L += ["## 1. 抓取狀態（manifest）", "", "| 資料集 | ok | empty | not_available |", "|---|---:|---:|---:|"]
        t = man.pivot_table(index="dataset", columns="status", values="file", aggfunc="count").fillna(0).astype(int)
        for ds, r in t.iterrows():
            L.append(f"| {ds} | {r.get('ok', 0):,} | {r.get('empty', 0):,} | {r.get('not_available', 0):,} |")
        L.append("")

    # ---------- 股票池與存活者偏差
    master = universe.stock_master(panel, off)
    master.to_csv(OUT / "stock_master.csv", index=False)
    dl = panel[next(k for k in panel if k.startswith("TaiwanStockDelisting"))]
    dl_ord = dl[dl["stock_id"].map(universe.is_ordinary_code) & (dl["date"] >= cfg["fetch"]["delisted_since"])]
    got = set(master["stock_id"])
    L += ["## 2. 股票池與存活者偏差", "",
          f"- 有股價的普通股：{len(master):,} 檔；其中目前已不在上市櫃清單（下市或轉板）：{int(master['delisted'].sum()):,} 檔",
          f"- {cfg['fetch']['delisted_since']} 後下市的普通股代號（FinMind 下市名單）：{dl_ord['stock_id'].nunique():,} 檔，"
          f"有抓到股價：{dl_ord['stock_id'].isin(got).sum():,} 檔",
          "- 金融保險：抓取時已依產業別排除（不在資料內）；下市股無產業別者，因無毛利科目在進場條件自然排除", "",
          "上市櫃起始日來源：", ""]
    for k, v in master["board_start_source"].value_counts().items():
        L.append(f"- {k}：{v:,} 檔")
    miss = sorted(set(dl_ord["stock_id"]) - got)
    if miss:
        L += ["", f"下市名單中無股價資料的代號（前 30 個）：{', '.join(miss[:30])}"]
    L.append("")

    # ---------- 缺值與異常
    px = panel["price"]
    px_o = px[px["stock_id"].map(universe.is_ordinary_code)]
    bs = px_o["stock_id"].map(dict(zip(master["stock_id"], master["board_start"])))
    on_board = pd.to_datetime(px_o["date"]) >= bs
    zero = (px_o["close"] <= 0).mean()
    rng_bad = ((px_o["open"] > px_o["high"]) | (px_o["open"] < px_o["low"]) | (px_o["close"] > px_o["high"]) |
               (px_o["close"] < px_o["low"])) & (px_o["close"] > 0)
    L += ["## 3. 股價缺值與異常", "",
          f"- 股價列數：{len(px_o):,}；收盤價 <= 0：{pct(zero)}；開／收超出高低範圍：{int(rng_bad.sum()):,} 列",
          f"- 只看上市櫃起始日之後（排除興櫃期間）：{int(on_board.sum()):,} 列；收盤價 <= 0：{pct((px_o.loc[on_board, 'close'] <= 0).mean())}；"
          f"開／收超出高低範圍：{int((rng_bad & on_board).sum()):,} 列", ""]
    mr = panel["month_revenue"]
    L += [f"- 月營收列數：{len(mr):,}；營收 <= 0：{int((mr['revenue'] <= 0).sum()):,}", ""]

    # ---------- 對帳
    rec = revenue_reconciliation(panel)
    rec.to_csv(OUT / "revenue_reconciliation.csv", index=False)
    L += ["## 4. 季營收 vs 同季 3 個月月營收合計（重編／重分類量化）", "",
          "| 年代 | 季數 | 中位數差 | 差 > 1% | 差 > 5% | 差 > 20% |", "|---|---:|---:|---:|---:|---:|"]
    for era, g in rec.groupby("era"):
        a = g["diff"].abs()
        L.append(f"| {era} | {len(g):,} | {g['diff'].median():.3%} | {pct((a > .01).mean())} | {pct((a > .05).mean())} | "
                 f"{pct((a > .2).mean())} |")
    L += ["", "差異大的前 15 筆見 revenue_reconciliation.csv。", ""]

    # ---------- 可使用日分布
    cal = pit.trading_calendar(panel, cfg["fetch"]["end_date"])
    mf = F.monthly_features(mr.head(0) if mr.empty else mr[mr["stock_id"].isin(master["stock_id"])], cal)
    if len(mf):
        mend = pd.to_datetime(dict(year=mf["rev_year"], month=mf["rev_month"], day=1)) + pd.offsets.MonthEnd(0)
        lag = (mf["rev_avail"] - mend).dt.days
    else:
        lag = pd.Series(dtype=float)
    L += ["## 5. 可使用日分布", "",
          "FinMind 沒有實際公告日（月營收 date 欄是次月 1 日），因此一律用保守規則（次月 11 日起第一個交易日）。",
          f"月營收：月底到可使用日的天數 中位數 {lag.median() if len(lag) else '—'}、最大 {lag.max() if len(lag) else '—'}", ""]

    # ---------- 公司行動
    ev = corporate.all_events(panel, off)
    ev.to_csv(OUT / "corporate_events.csv", index=False)
    cc = corporate_crosscheck(panel, ev[ev["kind"] != "reduction_inferred"])
    cc.to_csv(OUT / "corporate_crosscheck.csv", index=False)
    L += ["## 6. 公司行動（還原股價）", "", "| 類型 | 事件數 | 有股價可比對 | 前收盤一致 |", "|---|---:|---:|---:|"]
    for k, g in ev.groupby("kind"):
        c = cc[cc["kind"] == k]
        L.append(f"| {k} | {len(g):,} | {int(c['in_data'].sum()):,} | {pct(c.loc[c['in_data'], 'match'].mean())} |")
    yr = ev.assign(y=ev["date"].astype(str).str[:4]).pivot_table(index="y", columns="kind", values="factor",
                                                                  aggfunc="count").fillna(0).astype(int)
    L += ["", "逐年事件數：", "", "| 年 | " + " | ".join(yr.columns) + " |", "|---|" + "---:|" * len(yr.columns)]
    L += [f"| {y} | " + " | ".join(f"{v:,}" for v in r) + " |" for y, r in yr.iterrows()]
    L.append("")

    # ---------- 漲跌幅外跳空（還原後仍存在＝可能漏掉的公司行動）
    pxx = px_o[px_o["close"] > 0][["stock_id", "date", "close"]].copy()
    pxx["date"] = pd.to_datetime(pxx["date"])
    pxx = pxx.sort_values(["stock_id", "date"])
    fac = corporate.factor_table(ev, px_o)
    pxx = pxx.merge(fac, on=["stock_id", "date"], how="left")
    pxx["factor"] = pxx["factor"].fillna(1.0)
    pxx["r"] = pxx["close"] / (pxx.groupby("stock_id")["close"].shift() * pxx["factor"]) - 1
    lim = np.where(pxx["date"] < pd.Timestamp("2015-06-01"), 0.07, 0.10)
    gap = pxx[pxx["r"].abs() > lim + 0.01]
    gap = gap.merge(master[["stock_id", "board_start"]], on="stock_id", how="left")
    gap.to_csv(OUT / "unexplained_gaps.csv", index=False)
    yrs = pd.Timedelta(days=int(365.25 * cfg["universe"]["min_listed_years"]))
    win = gap[(gap["date"] >= gap["board_start"] + yrs) & (gap["date"] >= cfg["period"]["backtest_start"]) &
              (gap["date"] <= cfg["period"]["backtest_end"])]
    L += ["## 7. 還原後仍超過漲跌幅的日報酬", "",
          f"- 全部（含興櫃期間、上市初期無漲跌幅的前 5 日）：{len(gap):,} 筆、{gap['stock_id'].nunique():,} 檔",
          f"- **可交易期間**（上市櫃滿 3 年後、回測期間內）：{len(win):,} 筆、{win['stock_id'].nunique():,} 檔；"
          f"絕對值中位數 {win['r'].abs().median():.1%}；超過 30%：{int((win['r'].abs() > .3).sum()):,} 筆"
          f"（向上 {int((win['r'] > .3).sum())}、向下 {int((win['r'] < -.3).sum())}）",
          "- 多數為停牌數日後恢復交易（累積多日漲跌幅）；向下大跌保留（保守），向上大跳空已中性化或以股數推定減資", ""]
    md = "\n".join(L) + "\n"
    (OUT / "data_quality_report.md").write_text(md, encoding="utf-8")
    return md


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    a = ap.parse_args()
    print(report(Path(a.panel), load_config()))


if __name__ == "__main__":
    main()
