"""即時繪製 K 線盲看圖／複盤圖（版面比照 V1.3 圖庫 v2：1600×900 深色、T 收盤 = 100）。

只用 matplotlib 物件介面（不經 pyplot），可在背景執行緒安全地預先繪圖。
輸入是已正規化的單一案例視窗（x = 相對 T 的交易日，−80…+40），不讀任何外部資料。
"""
from io import BytesIO
from pathlib import Path

import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

PRE, POST = 80, 40
BG, PANEL, GRID, TXT, SUB, EDGE = "#0b1320", "#0b1320", "#1b2636", "#e8edf5", "#9aa7b8", "#2c3a4f"
UP, DOWN = "#e5485f", "#18a589"
EMA_COLORS = {5: "#e8b730", 10: "#22b5c9", 20: "#9b7be8", 23: "#e46fa8", 60: "#7c8796"}
VOL_MA = {5: "#e8b730", 20: "#22b5c9"}
MODE_LABEL = {"SIMULATED_EXIT": None, "INELIGIBLE_TARGET": "無前波目標", "RIGHT_CENSORED": "未出場",
              "NO_ENTRY": "未進場", "ERROR": "資料不足"}
FOOT = "來源：已封存 FinMind 私人原始行情｜V2 排除規則驗收｜價格依官方除權息還原｜研究用途，勿直接交易"
_FONT = None


FONT_DIR = Path(__file__).resolve().parent / "fonts"
BUNDLED_FAMILY = "Noto Sans CJK TC"


def _font():
    """優先使用隨程式附帶的精簡中文字型（fonts/，SIL OFL），雲端不需安裝系統字型。"""
    global _FONT
    if _FONT is None:
        for f in sorted(FONT_DIR.glob("NotoSansCJKtc-Subset-*.otf")):
            try:
                font_manager.fontManager.addfont(str(f))
            except (OSError, RuntimeError, ValueError):
                pass
        names = {f.name for f in font_manager.fontManager.ttflist}
        _FONT = next((n for n in (BUNDLED_FAMILY, "Noto Sans CJK JP", "Noto Sans TC",
                                  "WenQuanYi Zen Hei") if n in names), "DejaVu Sans")
    return _FONT


def _fig():
    fig = Figure(figsize=(16, 9), dpi=100, facecolor=BG)
    FigureCanvasAgg(fig)
    return fig


def _text(fig, x, y, s, **kw):
    kw.setdefault("color", TXT)
    fig.text(x, y, s, fontfamily=_font(), **kw)


def _axes(fig, right_panel):
    w = 0.645 if right_panel else 0.88
    ax = fig.add_axes([0.055, 0.32, w, 0.49], facecolor=PANEL)
    av = fig.add_axes([0.055, 0.135, w, 0.145], facecolor=PANEL, sharex=ax)
    for a in (ax, av):
        a.tick_params(colors=SUB, labelsize=9, length=0)
        a.yaxis.tick_right()
        a.grid(True, color=GRID, lw=0.8)
        for s in a.spines.values():
            s.set_visible(False)
        a.spines["right"].set_visible(True)
        a.spines["right"].set_color(EDGE)
    for t in ax.get_xticklabels():
        t.set_visible(False)
    return ax, av


def _draw(ax, av, w):
    x = w["x"]
    o, h, l, c = w["open"], w["high"], w["low"], w["close"]
    col = np.where(c >= o, UP, DOWN)
    ax.vlines(x, l, h, color=col, lw=0.9, zorder=2)
    ax.bar(x, np.maximum(np.abs(c - o), 0.05), bottom=np.minimum(o, c), width=0.62, color=col, zorder=3)
    for n, cl in EMA_COLORS.items():
        ax.plot(x, w[f"ema{n}"], color=cl, lw=1.0, label=f"EMA{n}", zorder=4)
    av.bar(x, w["vol_m"], width=0.62, color=col)
    for n, cl in VOL_MA.items():
        av.plot(x, w[f"vma{n}"], color=cl, lw=1.1)
    leg = ax.legend(loc="upper left", ncol=5, fontsize=9, frameon=True, bbox_to_anchor=(0, 1.1),
                    prop={"family": _font(), "size": 9})
    leg.get_frame().set_facecolor(BG)
    leg.get_frame().set_edgecolor(EDGE)
    for t in leg.get_texts():
        t.set_color(SUB)
    ax.set_ylabel("T 日股價 = 100", color=SUB, fontsize=10, fontfamily=_font())
    av.set_ylabel("量（百萬股）", color=SUB, fontsize=10, fontfamily=_font())


def _xticks(av, reveal):
    ticks = [-80, -60, -40, -20, 0] + ([20, 40] if reveal else [])
    av.set_xticks(ticks)
    av.set_xticklabels([("T" if t == 0 else (f"+{t}" if t > 0 else str(t))) for t in ticks])
    av.set_xlim(-PRE - 1, (POST if reveal else 0) + 1)


def _png(fig):
    buf = BytesIO()
    fig.savefig(buf, format="png", facecolor=BG, dpi=100)
    return buf.getvalue()


def _cut(w, last):
    keep = w["x"] <= last
    return {k: np.asarray(v)[keep] for k, v in w.items()}


def render_blind(w, case):
    """w：dict of arrays（x, open, high, low, close, ema5…ema60, vol_m, vma5, vma20），可含 T 之後資料，會自動截斷。"""
    w = _cut(w, 0)
    fig = _fig()
    _text(fig, 0.067, 0.92, f"{case['chart_id']} ・ 匿名盲看 ・ 僅顯示訊號 T 日以前", fontsize=19, weight="bold")
    _text(fig, 0.067, 0.885, "請先觀察價格整理、量能／放量、EMA 斜率與結構；作答後再開啟複盤圖。", color=SUB, fontsize=10)
    ax, av = _axes(fig, False)
    _draw(ax, av, w)
    for a in (ax, av):
        a.axvline(0, color="#c9d2de", ls=":", lw=1)
    _xticks(av, False)
    _text(fig, 0.055, 0.055, FOOT, color=SUB, fontsize=8.5)
    return _png(fig)


def _fmt_r(v):
    return f"{v:+.2f}R"


def render_reveal(w, case):
    """case 需含 chart_id, code, T, entry_n, stop_n（T 收盤 = 100 口徑）、結果欄位與八模式欄位。"""
    w = _cut(w, POST)
    fig = _fig()
    _text(fig, 0.055, 0.92, f"{case['chart_id']} ・ {case['code']} ・ T={case['T']} ・ 複盤", fontsize=19, weight="bold")
    _text(fig, 0.055, 0.885, "T+1 開盤假設進場 ・ 結構停損 R0 ・ 先達 2R 標籤 ・ 8 種出場規則淨 R（探索用途，價格依官方除權息還原）",
          color=SUB, fontsize=10)
    ax, av = _axes(fig, True)
    _draw(ax, av, w)
    for a in (ax, av):
        a.axvspan(0.5, POST + 1, color="#16243a", alpha=0.55, zorder=0)
        a.axvline(0, color="#c9d2de", ls=":", lw=1)
    e, s = case["entry_n"], case["stop_n"]
    tgt = e + 2 * (e - s)
    ax.axhline(e, color="#e8b730", ls="--", lw=0.9)
    ax.axhline(s, color="#e5485f", ls="--", lw=0.9)
    ax.axhline(tgt, color="#18a589", ls="--", lw=0.9)
    for y, label, c, va in ((e, "進場", "#e8b730", "bottom"), (s, "初停損", "#e5485f", "top"),
                            (tgt, "2R 目標", "#18a589", "bottom")):
        ax.text(-PRE + 0.5, y, label, color=c, fontsize=9, ha="left", va=va, fontfamily=_font())
    if case.get("days_to_2R"):
        d = int(case["days_to_2R"])
        ax.plot([d], [tgt], marker="o", ms=6, color="#18a589", zorder=6)
    _xticks(av, True)
    # 右側：八模式結果（比照原圖）＋ 2R 標籤
    x0 = 0.75
    _text(fig, x0, 0.80, "八模式結果對照", fontsize=14, weight="bold")
    _text(fig, x0, 0.765, "策略", color=SUB, fontsize=9.5)
    _text(fig, x0 + 0.085, 0.765, "淨 R", color=SUB, fontsize=9.5)
    _text(fig, 0.985, 0.765, "出場日", color=SUB, fontsize=9.5, ha="right")
    for k, m in enumerate(case.get("modes", [])):
        y = 0.725 - k * 0.04
        _text(fig, x0, y, m["mode"], fontsize=10.5)
        if m["status"] == "SIMULATED_EXIT" and m["R"] is not None:
            _text(fig, x0 + 0.085, y, _fmt_r(m["R"]), color=UP if m["R"] >= 0 else DOWN, fontsize=10.5, weight="bold")
            _text(fig, 0.985, y, (m["exit"] or "")[5:], color=SUB, fontsize=10, ha="right")
        else:
            _text(fig, x0 + 0.085, y, MODE_LABEL.get(m["status"]) or m["status"], color=SUB, fontsize=10)
    yb = 0.355
    _text(fig, x0, yb, "研究分類：成功案例（先達 2R）", fontsize=13, weight="bold")
    _text(fig, x0, yb - 0.04, f"R0 {case['R0_pct']:.2f}%（{case['R0_atr']:.2f} ATR）・ 第 {int(case['days_to_2R'])} 日達 2R",
          color=SUB, fontsize=10.5)
    _text(fig, x0, yb - 0.075, f"停損前最高 {_fmt_r(case['reachable_max_R'])} ・ 40 日最高 {_fmt_r(case['raw_max_R40'])}",
          color=SUB, fontsize=10.5)
    _text(fig, x0, yb - 0.11, f"T+5 {case['ret_T5']:+.1f}% ・ T+20 {case['ret_T20']:+.1f}% ・ T+40 {case['ret_T40']:+.1f}%",
          color=SUB, fontsize=10.5)
    med = case.get("median_net_R_8mode")
    _text(fig, x0, yb - 0.145, f"八模式淨 R 中位數 {_fmt_r(med)}" if med is not None else "八模式淨 R：無完整出場",
          color=SUB, fontsize=10.5)
    _text(fig, 0.055, 0.055, FOOT, color=SUB, fontsize=8.5)
    return _png(fig)
