"""主線 V2 方案 C：滾動（每年重訓）LightGBM 研究（規格 §7）。

每個預測年 Y（2019～2026）：只用「Y 第一個交易日往前 40 個交易日之前」的事件訓練，預測 Y 年事件。
目標：各代表出場的淨報酬 %（迴歸）與淨報酬 > 0（分類）。評估：預測分數前 10%／20% 的逐筆指標，
與同年全部事件基準比較；特徵重要性用 LightGBM pred_contrib（SHAP 值）平均絕對值。
用法
  python -m research_v2.mainline.study_c --build BUILD_DIR --data V2_ARTIFACT_DIR --out OUT_DIR
"""
import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from research_v2.mainline.exits import EXIT_IDS
from research_v2.mainline.generic_features import GENERIC
from research_v2.mainline.metrics import summarize

YEARS = range(2019, 2027)
EXITS = ["H5", "H20", "EMA10X", "TS3_EMA10X", "SL10_TP20", "RT2"]
A_FEATS = (["r_prev1", "r_avg5", "r_avg60", "t_ret", "t_body_ratio", "t_close_pos", "gap_t1",
            "dev_ema20_t", "dev_ema20_tm1", "ema20_slope5_t", "pos252_t", "pos252_tm1",
            "mkt_dev_ema20_t", "mkt_dev_ema20_tm1", "mkt_slope5_t", "mkt_slope5_tm1", "mkt_ret20_tm1",
            "heat_a", "heat_b_vw", "heat_b_ew", "heat_c_n", "heat_c_ratio"]
           + ["low_base", "spring_reclaim", "bullish_fvg", "prior_20d_breakout", "prior_52w_breakout",
              "breakout_momentum", "support_resistance_flip", "ath"])
PARAMS = dict(n_estimators=300, learning_rate=0.03, num_leaves=31, min_child_samples=300, subsample=0.8,
              subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=0, verbose=-1, n_jobs=4)


def walk_forward_split(dates: pd.Series, year: int, embargo: int = 40):
    """回傳 (train_mask, test_mask)。交易日曆取自事件日期本身。"""
    cal = np.array(sorted(dates.unique()))
    first = np.searchsorted(cal, f"{year}-01-01")
    cut = cal[max(first - embargo, 0)]
    d = dates.to_numpy()
    return d < cut, pd.Series(d).str[:4].eq(str(year)).to_numpy()


def run(ev: pd.DataFrame, net: pd.DataFrame, out: Path, exits=EXITS, years=YEARS, log=print):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    feats = [c for c in A_FEATS + GENERIC if c in ev]
    X = ev[feats].astype(float)
    rows, imp, preds = [], [], []
    for ex in exits:
        y = net[ex]
        for Y in years:
            tr, te = walk_forward_split(ev["date"], Y)
            tr = tr & y.notna().to_numpy()
            te = te & y.notna().to_numpy()
            if te.sum() < 100 or tr.sum() < 1000:
                continue
            reg = lgb.LGBMRegressor(objective="huber", alpha=5.0, **PARAMS).fit(X[tr], y[tr])
            clf = lgb.LGBMClassifier(**PARAMS).fit(X[tr], (y[tr] > 0).astype(int))
            p_reg, p_clf = reg.predict(X[te]), clf.predict_proba(X[te])[:, 1]
            sub = ev.loc[te, ["ev_id", "date", "year", "code"]].assign(net_pct=y[te].to_numpy(), days=0,
                                                                       exit_id=ex, p_reg=p_reg, p_clf=p_clf)
            preds.append(sub)
            contrib = reg.predict(X[te], pred_contrib=True)[:, :-1]
            imp.append(pd.DataFrame({"exit_id": ex, "year": Y, "feature": feats,
                                     "mean_abs_shap": np.abs(contrib).mean(0)}))
            for name, sc in (("reg", p_reg), ("clf", p_clf)):
                for q in (0.10, 0.20):
                    top = sub[sc >= np.quantile(sc, 1 - q)]
                    s = summarize(top)
                    rows.append({"exit_id": ex, "year": Y, "model": name, "top": q, "n": s["n"],
                                 "mean": s["mean"], "drop5": s["mean_drop_top5"], "win_rate": s["win_rate"]})
            b = summarize(sub)
            rows.append({"exit_id": ex, "year": Y, "model": "all", "top": 1.0, "n": b["n"], "mean": b["mean"],
                         "drop5": b["mean_drop_top5"], "win_rate": b["win_rate"]})
            log(f"{ex} {Y}: 訓練 {int(tr.sum()):,} 預測 {int(te.sum()):,}")
    res, imp, preds = pd.DataFrame(rows), pd.concat(imp), pd.concat(preds)
    res.to_parquet(out / "c_yearly.parquet", index=False)
    imp.to_parquet(out / "c_importance.parquet", index=False)
    preds.to_parquet(out / "c_predictions.parquet", index=False)
    return res, imp, preds


def pooled(preds: pd.DataFrame, model="reg", q=0.10) -> pd.DataFrame:
    """每年各自取前 q 的事件，合併後計算完整指標。"""
    col = "p_reg" if model == "reg" else "p_clf"
    out = []
    for ex, g in preds.groupby("exit_id"):
        top = g[g[col] >= g.groupby("year")[col].transform(lambda s: s.quantile(1 - q))]
        s = summarize(top, ci=True)
        b = summarize(g)
        out.append({"exit_id": ex, "model": model, "top": q, **{k: s[k] for k in (
            "n", "mean", "median", "win_rate", "profit_factor", "mean_drop_top5", "mean_drop_top10", "trim5_both",
            "pos_year_ratio", "worst_year_mean", "monthly_max_dd", "top_year_share")},
                    "ci_lo": s["ci95_date_cluster"][0], "ci_hi": s["ci95_date_cluster"][1],
                    "base_mean": b["mean"], "base_drop5": b["mean_drop_top5"]})
    return pd.DataFrame(out)


def _f(x, d=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{d}f}"


def report(res: pd.DataFrame, imp: pd.DataFrame, preds: pd.DataFrame) -> str:
    L = ["# 主線 V2｜方案 C 滾動機器學習研究報告", "",
         "> 每年只用「該年第一個交易日往前 40 個交易日之前」的事件訓練 LightGBM，預測該年事件（真正樣本外）。"
         "特徵 = 方案 A 全部因子（連續值）＋不依賴既有型態的通用形狀特徵。逐筆淨報酬 %（主成本）。"
         "訓練與預測母體為全部可進場事件（含 20 日內重複）；另列只看 20 日內首次事件的結果。", "",
         "## 1. 合併 2019–2026 樣本外：每年預測前 10%／20% 的事件", "",
         "| 出場 | 模型 | 前 | 母體 | n | 平均 | 中位數 | 勝率 | 刪5% | 刪10% | 正年比 | 最差年 | 95% CI | 同期全部平均 | 同期全部刪5% |",
         "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|"]
    for pop, pr in (("全部", preds), ("20日首次", preds[preds["first_in_20d"]])):
        for model in ("reg", "clf"):
            for q in (0.10, 0.20):
                for _, r in pooled(pr, model, q).iterrows():
                    L.append(f"| {r.exit_id} | {model} | {q:.0%} | {pop} | {int(r.n):,} | {_f(r['mean'])} | "
                             f"{_f(r['median'])} | {r.win_rate:.0%} | {_f(r.mean_drop_top5)} | {_f(r.mean_drop_top10)} | "
                             f"{_f(r.pos_year_ratio)} | {_f(r.worst_year_mean)} | [{_f(r.ci_lo)}, {_f(r.ci_hi)}] | "
                             f"{_f(r.base_mean)} | {_f(r.base_drop5)} |")
    L += ["", "## 2. 逐年：迴歸模型前 10% vs 全部事件（平均淨報酬 %）", "",
          "| 出場 | " + " | ".join(str(y) for y in YEARS) + " |", "|---|" + "---:|" * len(YEARS)]
    for ex, g in res.groupby("exit_id"):
        t = g[(g.model == "reg") & (g.top == 0.10)].set_index("year")["mean"]
        b = g[g.model == "all"].set_index("year")["mean"]
        L.append(f"| {ex} | " + " | ".join(f"{_f(t.get(y))}（{_f(b.get(y))}）" for y in YEARS) + " |")
    L += ["", "括號內為同年全部事件平均。", "", "## 3. 特徵重要性（平均 |SHAP|，各出場平均）隨年份變化：前 15", ""]
    piv = imp.groupby(["feature", "year"])["mean_abs_shap"].mean().unstack()
    piv["avg"] = piv.mean(axis=1)
    piv = piv.sort_values("avg", ascending=False).head(15)
    L += ["| 特徵 | " + " | ".join(str(c) for c in piv.columns[:-1]) + " | 平均 |", "|---|" + "---:|" * len(piv.columns)]
    for f_, r in piv.iterrows():
        L.append(f"| {f_} | " + " | ".join(_f(v, 3) for v in r.to_numpy()) + " |")
    L += ["", "## 已知限制", "", "- 2025–2026 已在方案 A 的保留期設計中；本方案逐年預測仍為模型未見資料，但研究設計可能受 A 影響。",
          "- 同日多檔事件高度相關，信賴區間以交易日期分群 bootstrap。前 q% 依每年預測分數切分，實際上線時需以當時可得的分數門檻取代。",
          "- 模型未調參（固定參數），避免在樣本外期間挑選設定。", ""]
    return "\n".join(L)


def main():
    from research_v2.mainline.events import load_panel
    from research_v2.mainline.features import pit_adjusted
    from research_v2.mainline.generic_features import generic_features
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ev = pd.read_parquet(Path(a.build) / "events_features.parquet")
    ev = ev[~ev["censored"] & (ev["entry_status"] == "OK")].reset_index(drop=True)
    panel, _ = load_panel(Path(a.data), Path(a.factors))
    ev = generic_features(pit_adjusted(panel), ev)
    tr = pd.read_parquet(Path(a.build) / "trades.parquet", columns=["ev_id", "cost", "exit_id", "status", "net_pct"])
    tr = tr[(tr["cost"] == "main") & (tr["status"] == "OK") & tr["exit_id"].isin(EXITS)]
    net = tr.pivot(index="ev_id", columns="exit_id", values="net_pct").reindex(ev["ev_id"]).reset_index(drop=True)
    res, imp, preds = run(ev, net, Path(a.out))
    preds = preds.merge(ev[["ev_id", "first_in_20d"]], on="ev_id")
    txt = report(res, imp, preds)
    (Path(a.out) / "report_c.md").write_text(txt)
    print(txt[:2000])


if __name__ == "__main__":
    main()
