"""分階段執行（第 9 節）。每個測試過的組合都寫進 results/test_registry.csv（含失敗的）。

  python -m research.fundamental_valuation_backtest.src.run --stage 1 --panel PANEL_DIR
  python -m research.fundamental_valuation_backtest.src.run --stage 2 --panel PANEL_DIR
  python -m research.fundamental_valuation_backtest.src.run --stage 3 --panel PANEL_DIR   # 只讀 config_locked.yaml，只跑一次

每次執行建立 results/<run_id>/：config.yaml 副本、git commit、資料 manifest SHA、各組合摘要、淨值與交易明細。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from . import benchmarks as B
from . import corporate, engine, metrics, pit, universe
from . import features as F
from .fetch import ROOT, load_config

RESULTS = ROOT / "results"
REGISTRY = RESULTS / "test_registry.csv"


def git_hash() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


# ------------------------------------------------------------------ 準備
class Context:
    def __init__(self, cfg: dict, panel_dir: Path, derived: Path | None = None, verbose=True):
        self.cfg, self.panel_dir = cfg, Path(panel_dir)
        self.derived = derived or self.panel_dir.parent / "derived"
        self.derived.mkdir(parents=True, exist_ok=True)
        say = print if verbose else (lambda *a: None)
        self.panel = pit.load_panel(self.panel_dir)
        self.cal = pit.trading_calendar(self.panel, cfg["fetch"]["end_date"])
        self.ev = pit.evaluation_dates(self.cal, cfg["period"]["backtest_start"], cfg["fetch"]["end_date"], cfg["pit"])
        off = self.panel_dir / "official"
        self.master = universe.stock_master(self.panel, off if off.is_dir() else None)
        self.events = corporate.all_events(self.panel, off if off.is_dir() else None)
        self.factors = corporate.factor_table(self.events)
        ids = self.master["stock_id"].tolist()
        start = self.cal[self.cal.searchsorted(pd.Timestamp(cfg["period"]["backtest_start"])) - 300]
        self.mcal = self.cal[self.cal >= start]
        say(f"股票 {len(ids)} 檔；交易日 {len(self.mcal)}；評估日 {len(self.ev)}；公司行動事件 {len(self.events)}")
        self.md = engine.build_market(self.panel["price"], self.factors, self.mcal, ids)
        self.elig = universe.eligible_mask(self.md, self.master, cfg["universe"])
        self.board_start = dict(zip(self.master["stock_id"], self.master["board_start"]))
        self.etf = engine.build_etf(B.etf_price(self.panel), B.etf_factors(self.panel), self.mcal)
        self._feats = {}

    def features(self, version: str, extra_lag: int = 0) -> pd.DataFrame:
        key = (version, extra_lag)
        if key in self._feats:
            return self._feats[key]
        sig = hashlib.sha256((self.panel_dir / "panel_manifest.csv").read_bytes()).hexdigest()[:12] \
            if (self.panel_dir / "panel_manifest.csv").is_file() else "nomani"
        f = self.derived / f"features_{version}_lag{extra_lag}_{sig}.parquet"
        if f.is_file():
            df = pd.read_parquet(f)
        else:
            df = F.compute_features(self.panel, self.cal, self.ev["date"], self.cfg, version, extra_lag,
                                    board_start=self.board_start)
            df = self.add_technical(df)
            df.to_parquet(f, index=False)
        self._feats[key] = df
        return df

    def add_technical(self, df: pd.DataFrame) -> pd.DataFrame:
        col, md = self.md.col, self.md
        ti = md.dates.get_indexer(pd.DatetimeIndex(df["date"]))
        ji = np.array([col.get(s, -1) for s in df["stock_id"]])
        ok = (ti >= 0) & (ji >= 0)
        a = np.full(len(df), np.nan)
        m60, e21 = a.copy(), a.copy()
        a[ok] = md.adj_close[ti[ok], ji[ok]]
        m60[ok] = md.ma60_adj[ti[ok], ji[ok]]
        e21[ok] = md.ema21_adj[ti[ok], ji[ok]]
        df["above_ma60"] = a > m60
        df["above_ema21"] = a > e21
        if "inst" in self.panel:
            df = df.merge(self.foreign_20d(), on=["stock_id", "date"], how="left")
        else:
            df["foreign_20d"] = np.nan
        return df

    def foreign_20d(self) -> pd.DataFrame:
        """外資 20 日買超（股數）÷ 已發行股數；只用評估日（含）以前 20 個交易日。"""
        x = self.panel["inst"]
        x = x[x["name"].astype(str).str.startswith("Foreign_Investor")]
        x = x.assign(net=x["buy"] - x["sell"], date=pd.to_datetime(x["date"]))
        x = x.groupby(["stock_id", "date"])["net"].sum().reset_index()
        piv = x.pivot(index="date", columns="stock_id", values="net").reindex(self.cal).fillna(0).rolling(20).sum()
        sh = self.panel["shares"].assign(date=lambda s: pd.to_datetime(s["date"]))
        shp = sh.pivot_table(index="date", columns="stock_id", values="shares_issued", aggfunc="last") \
            .reindex(self.cal).ffill().reindex(columns=piv.columns)
        r = (piv / shp).reindex(pd.DatetimeIndex(self.ev["date"]))
        r = r.stack().rename("foreign_20d").reset_index().rename(columns={"level_0": "date"})
        return r

    def bench(self, start, end, capital=None):
        capital = capital or self.cfg["portfolio"]["initial_capital"]
        b = {"0050": B.bench_0050(self.panel, self.mcal, start, end, capital, self.cfg["costs"]),
             "TAIEX": B.bench_index(self.panel, "TAIEX", self.mcal, start, end, capital)}
        rev_dates = self.ev[self.ev["kind"].str.contains("revenue")]["date"]
        b["EW"] = B.bench_equal_weight(self.md, self.elig, rev_dates, start, end, capital)
        return b


# ------------------------------------------------------------------ 單一組合
def run_combo(ctx: Context, period: tuple[str, str], exit_method: str, n: int, eps_version="A", rev_thr=None,
              opt_filter=None, cash_mode="C0", capital=None, integer_shares=False, base_x3="X3a",
              slippage=None, commission_discount=None, extra_lag=0, keep_val=None):
    cfg = ctx.cfg
    ecfg = dict(cfg["entry"])
    if rev_thr is not None:
        ecfg["rev3m_yoy_min"] = rev_thr
    ecfg["optional_filter"] = opt_filter
    ccfg = dict(cfg["costs"])
    if slippage is not None:
        ccfg["slippage"] = slippage
    if commission_discount is not None:
        ccfg["commission_discount"] = commission_discount
    rcfg = cfg if keep_val is None else {**cfg, "exit": {**cfg["exit"], "x3_keep_valuation_exit": keep_val}}
    feats = ctx.features(eps_version, extra_lag)
    res = engine.run_backtest(ctx.md, feats, ctx.elig, ctx.ev["date"], rcfg, period[0], period[1],
                              exit_method=exit_method, n_max=n, cash_mode=cash_mode, capital=capital,
                              integer_shares=integer_shares, etf=ctx.etf, base_x3=base_x3, entry_cfg=ecfg,
                              costs_cfg=ccfg)
    b = ctx.bench(period[0], period[1], capital)
    nav = res["nav"]["nav"]
    subs = [s for s in cfg["period"]["subperiods"] if s[0] >= period[0] and s[1] <= period[1]]
    summ = metrics.summary(nav, b["0050"], subs)
    summ.update({f"vs_EW_excess": metrics.cagr(nav) - metrics.cagr(b["EW"].dropna()),
                 "ew_cagr": metrics.cagr(b["EW"].dropna()), "taiex_cagr": metrics.cagr(b["TAIEX"])})
    summ.update(metrics.trade_stats(res["trades"]))
    summ.update(metrics.portfolio_stats(res))
    summ.update({f"drop_top_{k}": v for k, v in metrics.drop_top_stock(res, b["0050"]).items()})
    params = dict(period=f"{period[0]}~{period[1]}", exit=exit_method, n=n, eps_version=eps_version,
                  rev_thr=ecfg["rev3m_yoy_min"], filter=opt_filter or "無", cash=cash_mode,
                  capital=capital or cfg["portfolio"]["initial_capital"], integer_shares=integer_shares,
                  base_x3=base_x3 if exit_method.startswith("X4") else "", slippage=ccfg["slippage"],
                  commission_discount=ccfg["commission_discount"], extra_lag=extra_lag,
                  keep_val=rcfg["exit"].get("x3_keep_valuation_exit", True))
    return params, summ, res, b


def register(stage: str, run_id: str, params: dict, summ: dict, note=""):
    RESULTS.mkdir(parents=True, exist_ok=True)
    row = {"test_id": 0, "stage": stage, "run_id": run_id, "time_utc": datetime.now(timezone.utc).isoformat()[:19],
           **params, **{k: summ.get(k) for k in ("cagr", "bench_cagr", "excess", "ir", "mdd", "bench_mdd", "mdd_ratio",
                                                 "subperiod_wins", "n_trades", "win_rate", "ew_cagr")}, "note": note}
    old = pd.read_csv(REGISTRY) if REGISTRY.is_file() else pd.DataFrame()
    row["test_id"] = len(old) + 1
    pd.concat([old, pd.DataFrame([row])], ignore_index=True).to_csv(REGISTRY, index=False)
    return row["test_id"]


def new_run_dir(stage: str, cfg_path: Path, panel_dir: Path) -> tuple[str, Path]:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"_stage{stage}"
    d = RESULTS / run_id
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cfg_path, d / cfg_path.name)
    meta = dict(run_id=run_id, stage=stage, git_commit=git_hash(), config=cfg_path.name)
    pm = Path(panel_dir) / "panel_manifest.csv"
    if pm.is_file():
        shutil.copy2(pm, d / "panel_manifest.csv")
        meta["panel_manifest_sha256"] = hashlib.sha256(pm.read_bytes()).hexdigest()
    (d / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return run_id, d


def save_combo(d: Path, tag: str, params, summ, res, b):
    sub = d / tag
    sub.mkdir(exist_ok=True)
    (sub / "summary.json").write_text(json.dumps({"params": params, "summary": summ}, ensure_ascii=False,
                                                  indent=1, default=str))
    nav = res["nav"].copy()
    for k, s in b.items():
        nav[f"bench_{k}"] = s.reindex(nav.index)
    nav.to_parquet(sub / "nav.parquet")
    if len(res["trades"]):
        res["trades"].to_csv(sub / "trades.csv", index=False)
    res["eval_log"].to_csv(sub / "eval_log.csv", index=False)


# ------------------------------------------------------------------ 階段
STAGE1_EXITS = ["X0", "X1", "X2", "X3a", "X3b"]


def stage1(ctx: Context, cfg_path: Path):
    run_id, d = new_run_dir("1", cfg_path, ctx.panel_dir)
    period = tuple(ctx.cfg["period"]["in_sample"])
    rows = []
    for x in STAGE1_EXITS:
        for n in (10, 20):
            params, summ, res, b = run_combo(ctx, period, x, n)
            tid = register("1", run_id, params, summ)
            save_combo(d, f"{x}_N{n}", params, summ, res, b)
            rows.append({"test_id": tid, **params, **summ})
            print(f"  {x} N={n}: 年化 {summ['cagr']:.2%}  0050 {summ['bench_cagr']:.2%}  IR {summ['ir']:.2f}  "
                  f"MDD {summ['mdd']:.1%}  交易 {summ.get('n_trades', 0)}")
    tab = pd.DataFrame(rows)
    tab.to_csv(d / "stage1_table.csv", index=False)
    best = (tab.groupby("exit").agg(ir=("ir", "mean"), mdd=("mdd", "mean"))
            .sort_values(["ir", "mdd"], ascending=[False, False]))
    (d / "stage1_selection.json").write_text(json.dumps({"ranking": best.reset_index().to_dict("records"),
                                                         "selected": best.index[:2].tolist()},
                                                        ensure_ascii=False, indent=1))
    print(best)
    return run_id, best.index[:2].tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["1", "2", "3"])
    ap.add_argument("--panel", required=True)
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    a = ap.parse_args()
    cfg_path = Path(a.config)
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    ctx = Context(cfg, Path(a.panel))
    if a.stage == "1":
        stage1(ctx, cfg_path)
    else:
        raise SystemExit("階段 2／3 尚未實作（等階段 1 結果）")


if __name__ == "__main__":
    main()
