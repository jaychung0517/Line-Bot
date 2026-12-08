"""GG 波段回測報告：讀 run.py 的輸出，寫 Markdown（只含彙總數字，不含逐筆授權資料）。

用法：python -m research_v2.gg_swing.report --bt RUN_OUT --out research_v2/reports/gg_swing_YYYYMMDD.md \
          [--index-raw RESEARCH_INDEX_RAW]   # 有的話計算 0050 含息買進持有基準
逐筆統計口徑
  同一組（版本 × 進場 × 出場）同一檔股票，前一筆尚未出場時的新訊號不重複計算（實際也不會重複買）。
  大盤弱勢（TAIEX < EMA21）只保留 A+（規格規則）；資料結束仍持有（OPEN_END）不列入。
主要組合（事先登錄）：v2 × L × X0（規格原版出場與進場、套用三項修正）。挑選只看樣本內（2016–2021）。
組別：v1 原版、v2 修正版、v2s 修正版＋停損變體（結構停損 > 8% 時改用訊號日最低價，仍須 ≤ 8%）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.gg_swing.run import IS_END
from research_v2.gg_swing.signals import SCORE_ITEMS
from research_v2.gg_swing.trades import EXITS

PRIMARY = ("v2", "L", "X0")
EXIT_TXT = {"X0": "規格原版（EMA21／乖離後 EMA9，進場起生效）", "X1": "均線追蹤到 +2R 後才生效",
            "X2": "EMA21 改 EMA10", "X3": "+2R 全出", "X4": "+2R 後跌破前 5 日低點", "X5": "+2R 賣 1/3、其餘抱滿 15 日"}
MODE_TXT = {"L": "限價（收盤×1.01）", "O8": "開盤（≤ +8%）"}
VER_TXT = {"v1": "原版", "v2": "修正版", "v2s": "修正版＋訊號日低點停損"}


def pct(x, d=1):
    return "—" if x is None or not np.isfinite(x) else f"{x * 100:+.{d}f}%"


def num(x, d=2):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"


def dedupe(t: pd.DataFrame) -> pd.DataFrame:
    keep = []
    for _, g in t.sort_values("entry_date").groupby(["variant", "entry_mode", "exit_id", "code"], sort=False):
        last_exit = ""
        for idx, ent, ex in zip(g.index, g["entry_date"], g["exit_date"]):
            if ent > last_exit:
                keep.append(idx)
                last_exit = ex
    return t.loc[keep]


def trade_universe(bt: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    sig = pd.read_parquet(bt / "signals.parquet")
    tr = pd.read_parquet(bt / "trades.parquet")
    t = tr[tr["exit_id"].notna()].merge(
        sig.drop(columns=["pivot", "stop_ref", "close", "low", "raw_close"]).rename(columns={"date": "signal_date"}),
        on=["code", "signal_date", "version"], how="left")
    t = t[t["market_up"] | (t["grade"] == "A+")]
    t = t[t["status"] == "CLOSED"]
    t = dedupe(t)
    ew = pd.read_parquet(bt / "ew_index.parquet").set_index("date")["close"]
    a = ew.reindex(t["signal_date"]).to_numpy()
    b = ew.reindex(t["exit_date"]).to_numpy()
    t["ew_ret"] = b / a - 1
    t["period"] = np.where(t["signal_date"] <= IS_END, "樣本內", "樣本外")
    t["year"] = t["signal_date"].str[:4]
    return t, sig


def stats(g: pd.DataFrame) -> dict:
    r = g["net_R"].dropna()
    ret = g["net_ret"].dropna()
    if not len(r):
        return {"n": 0}
    gain, loss = ret[ret > 0].sum(), -ret[ret < 0].sum()
    return {"n": len(r), "win": (r > 0).mean(), "R": r.mean(), "R_med": r.median(), "R_main": g["net_R_main"].mean(),
            "ret": ret.mean(), "pf": gain / loss if loss > 0 else np.inf, "days": g["days"].mean(),
            "ew": g["ew_ret"].mean(), "ex": (g["net_ret"] - g["ew_ret"]).mean()}


HDR = "| {} | 筆數 | 勝率 | 平均淨R | 中位數R | 平均淨R（主成本） | 平均淨報酬 | 獲利因子 | 平均持有日 | 同期等權全市場 | 超額 |"


def row(label, s) -> str:
    if s.get("n", 0) == 0:
        return f"| {label} | 0 |" + " — |" * 9
    return (f"| {label} | {s['n']} | {s['win']:.0%} | {num(s['R'])} | {num(s['R_med'])} | {num(s['R_main'])} | "
            f"{pct(s['ret'], 2)} | {s['pf']:.2f} | {s['days']:.1f} | {pct(s['ew'], 2)} | {pct(s['ex'], 2)} |")


def table(first_col, items) -> list[str]:
    return [HDR.format(first_col), "|---" + "|---:" * 10 + "|"] + [row(k, stats(g)) for k, g in items]


def _curve_metrics(s: pd.Series, d0: str, d1: str) -> dict:
    out = {}
    for name, a, b in (("all", d0, d1), ("is", d0, IS_END), ("oos", IS_END, d1)):
        x = s[(s.index >= a) & (s.index <= b)]
        if len(x) < 20:
            continue
        yrs = (pd.Timestamp(x.index[-1]) - pd.Timestamp(x.index[0])).days / 365.25
        v = x.to_numpy(float)
        out[name] = {"cagr": (v[-1] / v[0]) ** (1 / yrs) - 1, "mdd": float((v / np.maximum.accumulate(v) - 1).min())}
    return out


def benchmarks(index_raw: Path | None, d0: str, d1: str) -> dict:
    """0050 含息買進持有、目前使用的大盤策略 B＋I＋底部（跌 25%、底部 2 倍、不融資；與 index_strategy.py 相同）。
    兩者都用 research_index 的引擎（2000 年起連續模擬，含 2.8 折手續費與 ETF 證交稅），截取同期間。"""
    if not index_raw:
        return {}
    from research_index.series import build
    from research_index.strategies import buy_hold
    from research_index.strategies6 import combined_switch
    from research_index.study import prepare, run_one
    df, _ = build(index_raw)
    full, mask = prepare(df)
    f = full[["date", "taiex_close"]]
    curves = {"0050 含息買進持有": run_one(full, mask, *buy_hold(f, "50"), {"w_50": 1.0}),
              "大盤 B＋I＋底部（目前使用）": run_one(full, mask, *combined_switch(f, kind="dd", x=25, bottom_lever=2.0),
                                           {"w_50": 1.0})}
    return {k: _curve_metrics(c.set_index("date")["equity"], d0, d1) for k, c in curves.items()}


def _beats(m: dict, b: dict) -> bool:
    """事先登錄：年化較高且回撤不更大；或年化差 1 個百分點內但回撤少 5 個百分點以上。"""
    if not m or not b:
        return False
    return (m["cagr"] > b["cagr"] and m["mdd"] >= b["mdd"]) or \
        (abs(m["cagr"] - b["cagr"]) <= 0.01 and m["mdd"] >= b["mdd"] + 0.05)


def write(bt: Path, out: Path, index_raw: Path | None):
    t, sig = trade_universe(bt)
    meta = json.loads((bt / "run_meta.json").read_text())
    summ = json.loads((bt / "portfolio_summary.json").read_text())
    nav = pd.read_parquet(bt / "nav.parquet")
    L = [f"# GG 動能模式波段版：獨立回測（{pd.Timestamp.today():%Y-%m-%d}）", "",
         "> 規格：`docs/superpowers/specs/2026-12-08-gg-swing-backtest-design.md`。資料：V2 研究資料集（官方還原係數），"
         f"普通股 {meta['codes']} 檔，資料到 {meta['data_last']}。籌碼資料：{'有' if meta['chip'] else '**無（除錯用，不可當結論）**'}；"
         f"處置／注意名單：{'有' if meta['lists'] else '無'}。",
         "> 逐筆口徑：同組同股前一筆未出場不重複計；大盤弱勢只留 A+；資料結束仍持有者不列入。"
         "R 含來回成本 0.785%；「主成本」＝手續費 2.8 折、無滑價。超額＝淨報酬 − 同期間等權全市場（訊號日收盤到出場日）。",
         "> 同一天常有多檔同時發訊，交易彼此不獨立，實際不確定性比筆數看起來大。", "",
         "## 結論（人工撰寫）", "", "（待填）", ""]

    # 一、訊號數量
    L += ["## 一、訊號數量", "", "| 版本 | 型態 | 訊號 | 股票數 | 處置排除 | 注意股標記 |", "|---|---|---:|---:|---:|---:|"]
    for (v, p), g in sig.groupby(["version", "pattern"]):
        L.append(f"| {VER_TXT[v]} | {p} | {len(g)} | {g['code'].nunique()} | {int(g['disposal'].sum())} | "
                 f"{int(g['attention'].sum())} |")
    tr = pd.read_parquet(bt / "trades.parquet")
    st = tr.drop_duplicates(["code", "signal_date", "variant", "entry_mode"]).groupby(
        ["variant", "entry_mode", "status"]).size().unstack(fill_value=0)
    L += ["", "進場結果（每個訊號一次）：", "", "| 版本 | 進場 | " + " | ".join(st.columns) + " |",
          "|---|---" + "|---:" * len(st.columns) + "|"]
    L += [f"| {VER_TXT[v]} | {MODE_TXT[m]} | " + " | ".join(str(int(x)) for x in r) + " |"
          for (v, m), r in st.iterrows()] + [""]

    # 二、24 組逐筆
    L += ["## 二、36 組逐筆結果（規格成本）", ""]
    for per in ("樣本內", "樣本外"):
        L += [f"### {per}", ""]
        items = [(f"{VER_TXT[v]}｜{MODE_TXT[m]}｜{x}", g) for (v, m, x), g in
                 t[t["period"] == per].groupby(["variant", "entry_mode", "exit_id"])]
        L += table("組合", items) + [""]
    L += ["出場代號：" + "；".join(f"{k} {v}" for k, v in EXIT_TXT.items()), ""]
    is_tab = t[t["period"] == "樣本內"].groupby(["variant", "entry_mode", "exit_id"])["net_R"].agg(["mean", "size"])
    is_tab = is_tab[is_tab["size"] >= 30]
    best = is_tab["mean"].idxmax() if len(is_tab) else PRIMARY
    L += [f"樣本內平均淨 R 最高（≥ 30 筆）：**{VER_TXT[best[0]]}｜{MODE_TXT[best[1]]}｜{best[2]}**；"
          f"主要組合（事先登錄）：{VER_TXT[PRIMARY[0]]}｜{MODE_TXT[PRIMARY[1]]}｜{PRIMARY[2]}。", ""]

    # 三、分組（主要組合與樣本內最佳）
    for name, key in (("主要組合", PRIMARY), ("樣本內最佳", best)):
        g0 = t[(t["variant"] == key[0]) & (t["entry_mode"] == key[1]) & (t["exit_id"] == key[2])]
        L += [f"## 三、分組：{name}（{VER_TXT[key[0]]}｜{MODE_TXT[key[1]]}｜{key[2]}）", ""]
        L += table("樣本", [(p, g) for p, g in g0.groupby("period")]) + [""]
        L += table("型態", [(p, g) for p, g in g0.groupby("pattern")]) + [""]
        L += table("等級", [(p, g) for p, g in g0.groupby("grade")]) + [""]
        L += table("加分項", [(f"{k}：{'有' if b else '無'}", g) for k in SCORE_ITEMS
                              for b, g in g0.groupby(g0["g_" + k].astype(bool))]) + [""]
        L += table("大盤", [("多頭" if b else "弱勢（僅 A+）", g) for b, g in g0.groupby("market_up")]) + [""]
        L += table("注意股", [("T 日被公布注意" if b else "未被公布", g) for b, g in g0.groupby("attention")]) + [""]
        L += table("年份", [(y, g) for y, g in g0.groupby("year")]) + [""]
        L += table("出場原因", [(r, g) for r, g in g0.groupby("exit_reason")]) + [""]

    # 四、資金模擬
    d0, d1 = nav["date"].min(), nav["date"].max()
    bench = benchmarks(index_raw, d0, d1)
    L += ["## 四、資金模擬（淨值 30 萬、每筆風險 1%、最多 5 檔、同產業 2 檔、市值 ≤ 80%、未平倉風險 ≤ 5%）", "",
          f"期間 {d0}～{d1}。F＝固定風險，D＝回撤分級。", "",
          "| 組合 | 年化 | 最大回撤 | 最差年度 | 樣本內年化 | 樣本內回撤 | 樣本外年化 | 樣本外回撤 | 平均持股市值 | 筆數 | 產業上限擋掉 |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, b in bench.items():
        L.append(f"| **{k}** | {pct(b['all']['cagr'])} | {pct(b['all']['mdd'])} | — | "
                 f"{pct(b.get('is', {}).get('cagr'))} | {pct(b.get('is', {}).get('mdd'))} | "
                 f"{pct(b.get('oos', {}).get('cagr'))} | {pct(b.get('oos', {}).get('mdd'))} | — | — | — |")
    for k, m in sorted(summ.items()):
        L.append(f"| {k} | {pct(m['all']['cagr'])} | {pct(m['all']['mdd'])} | {pct(m['all']['worst_year'])} | "
                 f"{pct(m.get('is', {}).get('cagr'))} | {pct(m.get('is', {}).get('mdd'))} | "
                 f"{pct(m.get('oos', {}).get('cagr'))} | {pct(m.get('oos', {}).get('mdd'))} | "
                 f"{m['all']['exposure']:.0%} | {m['n_trades']} | {m['skips'].get('同產業已滿', 0)} |")
    L += ["", "組合代號：版本_進場_出場_資金規則。", ""]

    pis = {k: m["is"]["cagr"] for k, m in summ.items() if "is" in m and k.endswith("_F")}
    pbest = tuple(max(pis, key=pis.get).split("_")[:3]) if pis else best
    L += [f"資金模擬（F）樣本內年化最高：**{'_'.join(pbest)}_F**。", ""]

    # 五、判定
    L += ["## 五、事先登錄的判定", ""]
    for name, key in (("主要組合", PRIMARY), ("逐筆樣本內最佳", best), ("資金模擬樣本內最佳", pbest)):
        g0 = t[(t["variant"] == key[0]) & (t["entry_mode"] == key[1]) & (t["exit_id"] == key[2])]
        si, so = stats(g0[g0["period"] == "樣本內"]), stats(g0[g0["period"] == "樣本外"])
        ap, bb = stats(g0[g0["grade"] == "A+"]), stats(g0[g0["grade"] == "B"])
        m = summ.get("_".join(key) + "_F", {})
        rows = [("扣成本後期望值 ≥ +0.2R", stats(g0).get("R", np.nan) >= 0.2),
                ("樣本外期望值 ≥ 樣本內 50%", so.get("R", np.nan) >= 0.5 * si.get("R", np.nan) if si.get("R", 0) > 0
                 else False),
                ("資金模擬最大回撤 ≤ 20%", m.get("all", {}).get("mdd", -1) >= -0.20),
                ("A+ 平均 R 比 B 高 ≥ 0.2R", ap.get("R", np.nan) - bb.get("R", np.nan) >= 0.2)]
        for bk, b in bench.items():
            rows += [(f"對比{bk}：全期間有幫助", _beats(m.get("all", {}), b.get("all", {}))),
                     (f"對比{bk}：樣本外有幫助", _beats(m.get("oos", {}), b.get("oos", {})))]
        L += [f"**{name}（{'_'.join(key)}，資金模擬 F）**", "", "| 條件 | 結果 |", "|---|---|"]
        L += [f"| {k} | {'✅' if v else '❌'} |" for k, v in rows] + [""]
    out.write_text("\n".join(L) + "\n")
    print("寫入", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--index-raw")
    a = ap.parse_args()
    write(Path(a.bt), Path(a.out), Path(a.index_raw) if a.index_raw else None)


if __name__ == "__main__":
    main()
