"""繁體中文 PDF 報告（HANDOFF 第 11 節）。

用法：
  PYTHONPATH=. python -m research.fundamental_valuation_backtest.src.report --panel PANEL_DIR
讀 results/ 下最新的階段 1、2、3 結果與 test_registry.csv；股價路徑（右尾分析）用 panel 重建。
輸出：results/report/基本面估值回測報告.pdf 與圖檔。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import yaml

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from . import metrics  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
FONT = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"
font_manager.fontManager.addfont(FONT)
plt.rcParams["font.family"] = font_manager.FontProperties(fname=FONT).get_name()
plt.rcParams["axes.unicode_minus"] = False

C = {"策略": "#1f4e79", "0050": "#c0504d", "加權報酬指數": "#9bbb59", "等權股票池": "#8c8c8c"}
CRIT_NAMES = ["1 年化超額 >= 2pp", "2 資訊比率 >= 0.3", "3 最大回撤 <= 0050 × 1.2", "4 四個子期間至少 3 段贏 0050",
              "5 滑價 0.2% 仍贏 0050", "6 拿掉貢獻最大個股仍贏 0050"]
EXIT_NAMES = {"X0": "X0 每月重評分", "X1": "X1 到目標價", "X2": "X2 投資理由失效", "X3a": "X3a 到價後回落 15%",
              "X3b": "X3b 到價後破 60 日線", "X4a": "X4a 災難停損", "X4b": "X4b 結構停損"}


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    return f"{x:+.{d}%}" if sign else f"{x:.{d}%}"


def latest(pattern: str) -> Path:
    c = sorted(RESULTS.glob(pattern))
    if not c:
        raise SystemExit(f"找不到 {pattern}")
    return c[-1]


def load_combo(d: Path):
    s = json.loads((d / "summary.json").read_text())
    nav = pd.read_parquet(d / "nav.parquet")
    tr = pd.read_csv(d / "trades.csv", dtype={"stock_id": str}, parse_dates=["entry_date", "exit_date"]) \
        if (d / "trades.csv").is_file() else pd.DataFrame()
    return s["params"], s["summary"], nav, tr


def describe(p: dict) -> str:
    f = p.get("filter") or "無"
    return (f"{EXIT_NAMES.get(p['exit'], p['exit'])}、N={p['n']}、EPS 版本 {p['eps_version']}、"
            f"營收門檻 {float(p['rev_thr']):.0%}、選用條件 {f}")


# ------------------------------------------------------------------ 圖
def fig_nav(nav: pd.DataFrame, title: str, out: Path, oos_start=None):
    fig, ax = plt.subplots(figsize=(9, 4.6))
    for col, lab in [("nav", "策略"), ("bench_0050", "0050"), ("bench_TAIEX", "加權報酬指數"), ("bench_EW", "等權股票池")]:
        if col in nav and nav[col].notna().any():
            s = nav[col].dropna()
            ax.plot(s.index, s / s.iloc[0], label=lab, color=C[lab], lw=1.6 if lab == "策略" else 1.1)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}" if str(v)[0] in "235" else ""))
    if oos_start is not None:
        ax.axvline(pd.Timestamp(oos_start), color="k", ls="--", lw=0.8)
        ax.text(pd.Timestamp(oos_start), ax.get_ylim()[1], " 樣本外開始", va="top", fontsize=9)
    ax.set_title(title)
    ax.set_ylabel("淨值（起點 = 1，對數座標）")
    ax.grid(alpha=0.3, which="both")
    ax.legend(loc="upper left", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def fig_dd(nav: pd.DataFrame, title: str, out: Path):
    fig, ax = plt.subplots(figsize=(9, 3.4))
    for col, lab in [("nav", "策略"), ("bench_0050", "0050")]:
        s = nav[col].dropna()
        dd = s / s.cummax() - 1
        ax.fill_between(dd.index, dd, 0, alpha=0.35 if lab == "策略" else 0.2, color=C[lab], label=lab)
    ax.set_title(title)
    ax.set_ylabel("回撤")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.grid(alpha=0.3)
    ax.legend(loc="lower left", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def fig_hold(tr: pd.DataFrame, out: Path):
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.hist(tr["hold_days"], bins=40, color=C["策略"], alpha=0.8)
    ax.set_title("持有天數分布（日曆天）")
    ax.set_xlabel("持有天數")
    ax.set_ylabel("交易筆數")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


# ------------------------------------------------------------------ 右尾：時間停損會錯過的大贏家
def time_stop_analysis(tr: pd.DataFrame, panel_dir: Path | None, cfg: dict) -> tuple[pd.DataFrame, dict]:
    if tr.empty:
        return pd.DataFrame(), {}
    t = tr.sort_values("pnl", ascending=False).reset_index(drop=True)
    k = max(1, int(np.ceil(len(t) * 0.10)))
    top = t.head(k).copy()
    info = {"n_top": k, "top_share": top["pnl"].sum() / t["pnl"].sum() if t["pnl"].sum() else np.nan,
            "long_share": t.loc[t["hold_days"] > 180, "pnl"].sum() / t["pnl"].sum() if t["pnl"].sum() else np.nan}
    if panel_dir is None:
        return top, info
    from . import corporate, engine, pit
    panel = pit.load_panel(panel_dir)
    cal = pit.trading_calendar(panel, cfg["fetch"]["end_date"])
    off = Path(panel_dir) / "official"
    ev = corporate.all_events(panel, off if off.is_dir() else None)
    fac = corporate.factor_table(ev, panel["price"])
    ids = sorted(top["stock_id"].unique())
    md = engine.build_market(panel["price"], fac[fac["stock_id"].isin(ids)], cal, ids)
    for h in (20, 60, 120):
        vals = []
        for r in top.itertuples():
            j = md.col[r.stock_id]
            t0 = md.dates.searchsorted(r.entry_date)
            t1 = min(t0 + h, md.dates.searchsorted(r.exit_date))
            a0, a1 = md.adj_close[t0, j], md.adj_close[t1, j]
            vals.append(a1 / a0 - 1 if a0 > 0 else np.nan)
        top[f"ret_{h}d"] = vals
    info["cut_60d_losing"] = int((top["ret_60d"] < 0).sum())
    info["cut_120d_max"] = int((top["hold_days"] > 120 * 365 / 250).sum())
    return top, info


# ------------------------------------------------------------------ PDF
def build(panel_dir: Path | None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    pdfmetrics.registerFont(TTFont("WQY", FONT, subfontIndex=0))
    H1 = ParagraphStyle("h1", fontName="WQY", fontSize=16, leading=22, spaceAfter=8, spaceBefore=6)
    H2 = ParagraphStyle("h2", fontName="WQY", fontSize=12.5, leading=18, spaceAfter=5, spaceBefore=8)
    P = ParagraphStyle("p", fontName="WQY", fontSize=9.5, leading=14.5, wordWrap="CJK")
    SM = ParagraphStyle("sm", parent=P, fontSize=8, leading=11)
    BIG = ParagraphStyle("big", parent=P, fontSize=11.5, leading=17, textColor=colors.HexColor("#8b0000"))

    out = RESULTS / "report"
    out.mkdir(parents=True, exist_ok=True)
    s1d, s2d, s3d = latest("*_stage1"), latest("*_stage2"), latest("*_stage3")
    locked = yaml.safe_load((ROOT / "config_locked.yaml").read_text(encoding="utf-8"))
    cfg = locked
    verdict = json.loads((s3d / "stage3_verdict.json").read_text())
    reg = pd.read_csv(RESULTS / "test_registry.csv")
    s1 = pd.read_csv(s1d / "stage1_table.csv")
    s2 = pd.read_csv(s2d / "stage2_table.csv")

    pm, sm, nav_oos, tr_oos = load_combo(s3d / "main_oos_C0")
    _, sm_full, nav_full, tr_full = load_combo(s3d / "main_full_C0")
    pb, sb, nav_b_oos, _ = load_combo(s3d / "backup_oos_C0")
    oos0 = cfg["period"]["out_of_sample"][0]

    fig_nav(nav_full, "主組合 2010–2025 淨值（樣本內＋樣本外）", out / "nav_full.png", oos0)
    fig_nav(nav_oos, "主組合 樣本外 2019–2025 淨值", out / "nav_oos.png")
    fig_nav(nav_b_oos, "備選組合 樣本外 2019–2025 淨值", out / "nav_backup_oos.png")
    fig_dd(nav_full, "回撤：主組合 vs 0050（2010–2025）", out / "dd_full.png")
    if not tr_full.empty:
        fig_hold(tr_full, out / "hold.png")

    def tbl(rows, widths=None, font=8.5, head=1):
        t = Table(rows, colWidths=widths, repeatRows=head)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "WQY"), ("FONTSIZE", (0, 0), (-1, -1), font),
                               ("BACKGROUND", (0, 0), (-1, head - 1), colors.HexColor("#dde6f0")),
                               ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                               ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        return t

    def img(p, w=17):
        im = Image(str(p))
        r = im.imageHeight / im.imageWidth
        im.drawWidth, im.drawHeight = w * cm, w * cm * r
        return im

    S = []
    main_pass = verdict["main"]["verdict"]["pass"]
    S.append(Paragraph("基本面估值 × 條件式出場回測報告 V1.0", H1))
    S.append(Paragraph(f"資料終點 {cfg['fetch']['end_date']}；樣本內 {cfg['period']['in_sample'][0]}～"
                       f"{cfg['period']['in_sample'][1]}；樣本外 {oos0}～{cfg['period']['out_of_sample'][1]}；"
                       f"鎖定於 {locked['locked']['locked_at_utc']} UTC（{locked['locked']['from_run']}）", SM))

    # 1. 摘要
    S.append(Paragraph("1. 摘要", H2))
    S.append(Paragraph(f"<b>結論：主組合{'通過' if main_pass else '未通過'}事先訂定的成功標準。</b>"
                       + ("" if main_pass else "此方法無法穩定贏過 0050，建議資金以指數為主。"), BIG))
    S.append(Paragraph(f"主組合：{describe(pm)}；現金閒置不投資（C0）；100 萬元、可零股。", P))
    S.append(Paragraph(f"備選組合：{describe(pb)}。", P))
    S.append(Paragraph(
        f"樣本外（{oos0} 起）主組合年化 {pct(sm['cagr'])}，0050 含息 {pct(sm['bench_cagr'])}，"
        f"差距 {pct(sm['excess'], sign=True)}；資訊比率 {sm['ir']:.2f}；最大回撤 {pct(sm['mdd'])}"
        f"（0050 {pct(sm['bench_mdd'])}）。備選組合年化 {pct(sb['cagr'])}，差距 {pct(sb['excess'], sign=True)}。", P))
    S.append(Spacer(1, 4))
    rows = [["成功標準（樣本外）", "主組合", "備選組合"]]
    for k in CRIT_NAMES:
        rows.append([k] + ["通過" if verdict[r]["verdict"]["criteria"].get(k) in (True, "True") else "未通過"
                           for r in ("main", "backup")])
    rows.append(["全部通過", "是" if main_pass else "否", "是" if verdict["backup"]["verdict"]["pass"] else "否"])
    S.append(tbl(rows, [8 * cm, 3 * cm, 3 * cm]))
    S.append(Spacer(1, 4))
    # 最接近通過的組合與差距
    gaps = []
    for role, (p_, s_) in (("主組合", (pm, sm)), ("備選組合", (pb, sb))):
        g = [f"超額 {pct(s_['excess'], sign=True)}（需 ≥ +2.0%）", f"資訊比率 {s_['ir']:.2f}（需 ≥ 0.30）",
             f"最大回撤 {pct(s_['mdd'])}（需 ≥ {pct(s_['bench_mdd'] * 1.2)}）"]
        gaps.append(Paragraph(f"{role}與標準的差距：" + "；".join(g), P))
    S += gaps
    # 單一年度檢查
    yr = pd.DataFrame({"策略": metrics.yearly(nav_oos["nav"]), "0050": metrics.yearly(nav_oos["bench_0050"])})
    yr["超額"] = yr["策略"] - yr["0050"]
    if yr["超額"].sum() > 0:
        S.append(Paragraph(f"樣本外逐年超額合計 {pct(yr['超額'].sum(), sign=True)}；最好的一年 {yr['超額'].idxmax()} 占 "
                           f"{yr['超額'].max() / yr['超額'].sum():.0%}（拿掉該年後合計 "
                           f"{pct(yr['超額'].sum() - yr['超額'].max(), sign=True)}）。", P))

    # 2. 淨值
    S.append(PageBreak())
    S.append(Paragraph("2. 淨值曲線（策略 vs 0050 vs 加權報酬指數 vs 等權股票池，對數座標）", H2))
    S.append(img(out / "nav_full.png"))
    S.append(img(out / "nav_oos.png"))
    S.append(img(out / "nav_backup_oos.png"))

    # 3. 年度報酬
    S.append(PageBreak())
    S.append(Paragraph("3. 年度報酬與相對 0050 的超額報酬（主組合 2010–2025，樣本外 = 2019 起）", H2))
    yf = pd.DataFrame({"策略": metrics.yearly(nav_full["nav"]), "0050": metrics.yearly(nav_full["bench_0050"]),
                       "加權報酬指數": metrics.yearly(nav_full["bench_TAIEX"]),
                       "等權股票池": metrics.yearly(nav_full["bench_EW"].dropna())})
    yf["超額（vs 0050）"] = yf["策略"] - yf["0050"]
    rows = [["年度", "策略", "0050", "加權報酬指數", "等權股票池", "超額（vs 0050）"]]
    for y, r in yf.iterrows():
        rows.append([f"{y}{'＊' if y >= int(oos0[:4]) else ''}"] + [pct(r[c], sign=(c.startswith("超額")))
                                                                  for c in yf.columns])
    S.append(tbl(rows, [2.2 * cm] + [2.8 * cm] * 5))
    S.append(Paragraph("＊ 樣本外年度。", SM))

    # 4. 回撤
    S.append(Paragraph("4. 回撤", H2))
    S.append(img(out / "dd_full.png"))
    rows = [["期間", "策略最大回撤", "0050 最大回撤", "回撤 ÷ 0050", "恢復天數", "最長水下天數"]]
    for lab, s_ in (("樣本外 2019–2025", sm), ("全期 2010–2025", sm_full)):
        rows.append([lab, pct(s_["mdd"]), pct(s_["bench_mdd"]), f"{s_['mdd_ratio']:.2f}",
                     "未恢復" if s_.get("recovery_days") is None or pd.isna(s_.get("recovery_days"))
                     else f"{s_['recovery_days']:.0f}", f"{s_['longest_underwater_days']:.0f}"])
    S.append(tbl(rows, [3.6 * cm] + [2.6 * cm] * 5))

    # 5. 出場方式比較
    S.append(PageBreak())
    S.append(Paragraph("5. 出場方式比較（階段 1，樣本內 2010–2018，全部 10 組）", H2))
    rows = [["出場方式", "N", "年化", "0050", "超額", "資訊比率", "最大回撤", "交易數", "勝率"]]
    for r in s1.itertuples():
        rows.append([EXIT_NAMES.get(r.exit, r.exit), r.n, pct(r.cagr), pct(r.bench_cagr), pct(r.excess, sign=True),
                     f"{r.ir:.2f}", pct(r.mdd), r.n_trades, pct(r.win_rate, 0)])
    S.append(tbl(rows, [4.2 * cm, 0.9 * cm] + [1.7 * cm] * 7))
    S.append(Paragraph("階段 1 依平均資訊比率（為主）與最大回撤（為輔）選出 X2、X3a；X3 的移動停利只在到達目標價後啟動，"
                       "因此實際觸發很少。", SM))
    S.append(Paragraph("階段 2（樣本內，一次只改一個因子）", H2))
    rows = [["id", "設定", "年化", "超額", "資訊比率", "最大回撤"]]
    for r in s2.itertuples():
        rows.append([r.test_id, Paragraph(f"{r.exit} N={r.n}：{r.note}", SM), pct(r.cagr), pct(r.excess, sign=True),
                     f"{r.ir:.2f}", pct(r.mdd)])
    S.append(tbl(rows, [0.9 * cm, 8.4 * cm, 1.8 * cm, 1.8 * cm, 1.7 * cm, 1.9 * cm], font=7.8))

    # 6. 交易統計
    S.append(PageBreak())
    S.append(Paragraph("6. 交易統計（主組合）", H2))
    rows = [["項目", "樣本外 2019–2025", "全期 2010–2025"]]
    for k, lab, f in [("n_trades", "交易筆數", "{:.0f}"), ("win_rate", "勝率", "p"), ("avg_win", "平均獲利", "p"),
                      ("avg_loss", "平均虧損", "p"), ("payoff", "盈虧比", "{:.2f}"),
                      ("hold_p25", "持有天數 P25", "{:.0f}"), ("hold_median", "持有天數中位數", "{:.0f}"),
                      ("hold_p75", "持有天數 P75", "{:.0f}"), ("hold_max", "最長持有天數", "{:.0f}")]:
        rows.append([lab] + [pct(s_.get(k)) if f == "p" else
                             (f.format(s_[k]) if s_.get(k) is not None and not pd.isna(s_.get(k)) else "—")
                             for s_ in (sm, sm_full)])
    S.append(tbl(rows, [5 * cm, 4 * cm, 4 * cm]))
    if (out / "hold.png").is_file():
        S.append(img(out / "hold.png", 15))
    rs = pd.DataFrame({"樣本外": metrics.exit_reason_share(tr_oos) if not tr_oos.empty else pd.Series(dtype=float),
                       "全期": metrics.exit_reason_share(tr_full)}).fillna(0)
    rows = [["出場原因", "樣本外占比", "全期占比"]] + [[i, pct(r["樣本外"]), pct(r["全期"])] for i, r in rs.iterrows()]
    S.append(tbl(rows, [7 * cm, 3 * cm, 3 * cm]))

    # 7. 右尾
    S.append(PageBreak())
    S.append(Paragraph("7. 右尾分析（主組合全期交易）", H2))
    top, info = time_stop_analysis(tr_full, panel_dir, cfg)
    if info:
        S.append(Paragraph(f"獲利最大的前 10%（{info['n_top']} 筆）交易，貢獻總損益的 {pct(info['top_share'], 0)}；"
                           f"持有超過 180 天的交易貢獻總損益的 {pct(info['long_share'], 0)}。", P))
        if "cut_60d_losing" in info:
            S.append(Paragraph(f"若加上「持有 60 個交易日仍虧損就出場」的時間停損，前 10% 大贏家中有 {info['cut_60d_losing']} 筆會被提早砍掉；"
                               f"若改成「最長持有 120 個交易日」，有 {info['cut_120d_max']} 筆會在原本的出場日之前被強制出場（錯過之後的漲幅，見下表 120 日欄 vs 報酬欄）。", P))
        cols = ["stock_id", "entry_date", "exit_date", "hold_days", "ret", "max_ret"] + \
            [c for c in ("ret_20d", "ret_60d", "ret_120d") if c in top]
        rows = [["代號", "進場", "出場", "持有天數", "報酬", "最大漲幅", "20 日", "60 日", "120 日"][:len(cols)]]
        for r in top[cols].head(20).itertuples(index=False):
            rows.append([r[0], str(r[1])[:10], str(r[2])[:10], f"{r[3]:.0f}"] + [pct(v, 0) for v in r[4:]])
        S.append(tbl(rows, [1.4 * cm, 2.1 * cm, 2.1 * cm, 1.5 * cm] + [1.7 * cm] * (len(cols) - 4), font=7.8))
        S.append(Paragraph("20／60／120 日欄位為進場後第 N 個交易日的還原報酬（若已先出場則取出場日）。", SM))

    # 8. 換手率等
    S.append(Paragraph("8. 換手率、平均持股檔數、現金閒置比例", H2))
    rows = [["項目", "樣本外", "全期"], ["年換手率", f"{sm['annual_turnover']:.2f}", f"{sm_full['annual_turnover']:.2f}"],
            ["平均持股檔數", f"{sm['avg_holdings']:.1f}", f"{sm_full['avg_holdings']:.1f}"],
            ["現金閒置比例", pct(sm["cash_idle"]), pct(sm_full["cash_idle"])]]
    S.append(tbl(rows, [5 * cm, 4 * cm, 4 * cm]))

    # 9. 成本敏感度
    S.append(Paragraph("9. 成本與情境敏感度（樣本外）", H2))
    rows = [["情境", "主組合年化", "主組合超額", "資訊比率", "備選年化", "備選超額"]]
    labels = {"oos_C0": "基準（C0 現金閒置）", "oos_C1": "C1 閒置現金停 0050", "oos_slip0.2": "滑價 0.2%",
              "oos_slip0.3": "滑價 0.3%", "oos_nodiscount": "手續費無折扣", "oos_lag30": "財報／營收再晚 30 天可用",
              "oos_300k_integer": "30 萬元、整股"}
    for tag, lab in labels.items():
        m_ = verdict["main"].get(tag)
        b_ = verdict["backup"].get(tag)
        rows.append([lab, pct(m_["cagr"]) if m_ else "—", pct(m_["excess"], sign=True) if m_ else "—",
                     f"{m_['ir']:.2f}" if m_ else "—", pct(b_["cagr"]) if b_ else "—",
                     pct(b_["excess"], sign=True) if b_ else "—"])
    S.append(tbl(rows, [5.2 * cm] + [2.3 * cm] * 5))

    # 10. 已知限制
    S.append(PageBreak())
    S.append(Paragraph("10. 已知限制", H2))
    for t in [
        "存活者偏差：股票池包含 2010 年後下市的普通股（FinMind 下市名單 195 個代號，183 個有股價；缺的 12 個都是金融股，"
        "本來就排除）。2010 年前下市者不影響回測期間。下市股以最後收盤價出場。",
        "財報重編與口徑：FinMind 只保留最新版本財報，無法還原當時公布的原始數字。季營收與 3 個月月營收合計，IFRS 期間"
        "差異超過 20% 的季占 2.8%、舊制 5.2%（多半是月營收為個體、季報為合併）。本益比區間用同一口徑自算，影響有限。",
        "可使用日：FinMind 沒有實際公告日，一律用法定期限（月營收次月 11 日；IFRS 季報 5/16、8/15、11/15、次年 4/1；"
        "舊制 5/1、9/1、11/1、次年 5/1）之後第一個交易日；另做「再晚 30 天」敏感度測試。",
        "本益比混用：歷史本益比區間用落後（TTM）EPS 自算，預估 EPS 是前瞻概念，兩者混用屬近似做法。",
        "排除金融保險股：其財報結構（無毛利）不適用本方法。",
        "還原股價：除權息用官方「減除股利參考價」（現金增資認購權不計，視為不認購），減資用官方資料；"
        "官方資料缺的年份（上市 2010、上櫃 2010–2013）以「跳空＋股數減少」推定 261 件，停牌後大跳空無事件者中性化 139 件。",
        "籌碼資料：三大法人買賣超 2012-05 以前不完整，投信條件（F4）在此之前不套用；"
        "外資條件（F1）改用外資持股股數（2005 起）。",
        "成交假設：收盤產生訊號、次日開盤成交（滑價 0.1%）；開盤鎖漲停不能買、鎖跌停不能賣（延後）；"
        "100 萬版本可零股，30 萬版本只買整股。",
    ]:
        S.append(Paragraph("• " + t, P))

    # 11. 測試總數
    S.append(Paragraph("11. 測試總數與過度擬合風險", H2))
    cnt = reg["stage"].astype(str).value_counts().to_dict()
    S.append(Paragraph(
        f"test_registry.csv 共記錄 {len(reg)} 個測試：階段 1 {cnt.get('1', 0)} 個、階段 2 {cnt.get('2', 0)} 個"
        f"（樣本內合計 {cnt.get('1', 0) + cnt.get('2', 0)} 個）、階段 3 {cnt.get('3', 0)} 個（樣本外，只跑一次，"
        "含主／備選組合與成本、現金、資金規模情境）。", P))
    S.append(Paragraph(
        "主組合是從樣本內 30 個設定中依資訊比率挑出最好的一個，樣本內數字含有選擇偏差；"
        "樣本外結果才是對這個方法的公平評估。樣本外結果出來後沒有修改任何參數；若要修改，必須另開版本並視為新的樣本內研究。", P))

    doc = SimpleDocTemplate(str(out / "基本面估值回測報告.pdf"), pagesize=A4, leftMargin=1.6 * cm,
                            rightMargin=1.6 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                            title="基本面估值 × 條件式出場回測報告", author="研究")
    doc.build(S)
    print("報告：", out / "基本面估值回測報告.pdf")
    return out / "基本面估值回測報告.pdf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=None)
    a = ap.parse_args()
    build(Path(a.panel) if a.panel else None)


if __name__ == "__main__":
    main()
