"""V2 副線圖庫：爆量後 2R 成功案例的盲看圖／複盤圖（版面比照 V1.3 GPT 圖庫 v2）。

案例定義（V2，可由參數調整）
  T        ：通過 V2 驗收的流動性爆量紅 K 事件（events.parquet，liquid & clean）
  進場     ：T+1 開盤價
  初始停損 ：stop_rule，預設 T 日最低價（"Tlow"）；R0 = 進場 − 停損，需介於 r_min～r_max
  成功     ：T+1～T+40 內，最高價先達 進場 + success_R × R0，且達標前未觸及停損
             （同一天同時觸及目標與停損時，保守視為先停損）
  價格     ：期間內有官方除權息／減資時，以還原係數換算成與進場價可比的口徑
  隔離     ：同股成功事件至少相隔 gap 個交易日

圖片
  blind/CH_xxxxxxxx_blind_v2.png  ：T−80～T，T 日收盤 = 100，不含代碼、日期、結果
  reveal/CH_xxxxxxxx_reveal_v2.png：T−80～T+40，含進場、初始停損、結果指標
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

PRE, POST, WARM = 80, 40, 160

BG, PANEL, GRID, TXT, SUB = "#0b1320", "#0b1320", "#1b2636", "#e8edf5", "#9aa7b8"
UP, DOWN = "#e5485f", "#18a589"
EMA_COLORS = {5: "#e8b730", 10: "#22b5c9", 20: "#9b7be8", 23: "#e46fa8", 60: "#7c8796"}
VOL_MA = {5: "#e8b730", 20: "#22b5c9"}
FOOT = "來源：已封存 FinMind 私人原始行情｜V2 排除規則驗收｜價格依官方除權息還原｜研究用途，勿直接交易"


def chart_id(code: str, t: str) -> str:
    return "CH_" + str(int(hashlib.sha256(f"v2|{code}|{t}".encode()).hexdigest(), 16) % 10**8).zfill(8)


# ---------------------------------------------------------------- 案例篩選
def load_prices(data: Path, factors: Path) -> pd.DataFrame:
    px = pd.read_parquet(data / "stock_daily.parquet",
                         columns=["code", "date", "open", "high", "low", "close", "volume"])
    px = px[px["code"].str.fullmatch(r"[1-9]\d{3}") & ~px["code"].str.startswith("91")]
    px = px.drop_duplicates(["code", "date"]).sort_values(["code", "date"]).reset_index(drop=True)
    f = pd.read_parquet(factors)
    px = px.merge(f, on=["code", "date"], how="left")
    px["factor"] = px["factor"].fillna(1.0)
    return px


def select_cases(px: pd.DataFrame, events: pd.DataFrame, stop_rule="Tlow", success_R=2.0,
                 r_min=0.01, r_max=0.15, gap=20) -> pd.DataFrame:
    idx = {k: i for i, k in enumerate(zip(px["code"], px["date"]))}
    O, H, L, F = (px[k].to_numpy() for k in ("open", "high", "low", "factor"))
    codes, dates = px["code"].to_numpy(), px["date"].to_numpy()
    look = {"Tlow": 1, "low3": 3, "low5": 5}[stop_rule]
    out = []
    for code, t, ratio in zip(events["code"], events["date"], events["ratio"]):
        i = idx[(code, t)]
        if i < WARM or i + POST >= len(px) or codes[i + POST] != code or codes[i - WARM] != code:
            continue
        entry = O[i + 1]
        stop = L[i - look + 1:i + 1].min()
        r = entry - stop
        if entry <= 0 or r <= 0 or not r_min <= r / entry <= r_max:
            continue
        adj = np.cumprod(np.r_[1.0, F[i + 2:i + POST + 1]])  # 事件日起價格 ÷ 係數 → 與進場可比
        h, lo = H[i + 1:i + POST + 1] / adj, L[i + 1:i + POST + 1] / adj
        hit = np.flatnonzero(h >= entry + success_R * r)
        stp = np.flatnonzero(lo <= stop)
        d_hit = hit[0] if len(hit) else 999
        d_stop = stp[0] if len(stp) else 999
        if not d_hit < d_stop:
            continue
        c = px["close"].to_numpy()[i + 1:i + POST + 1] / adj
        pre_dd = (lo[:d_hit + 1].min() - entry) / r
        out.append(dict(code=code, T=t, Tplus40=dates[i + POST], ratio=float(ratio), entry=float(entry),
                        initial_stop=float(stop), R0_pct=float(r / entry * 100),
                        max_R=float((h.max() - entry) / r), max_R_day=int(h.argmax() + 1),
                        days_to_target=int(d_hit + 1), dd_before_target_R=float(pre_dd),
                        ret_T5=float((c[4] / entry - 1) * 100), ret_T10=float((c[9] / entry - 1) * 100),
                        ret_T20=float((c[19] / entry - 1) * 100), ret_T40=float((c[39] / entry - 1) * 100),
                        stopped_later=bool(len(stp) > 0)))
    df = pd.DataFrame(out)
    if df.empty:
        return df
    # 同股隔離：依時間保留，與前一筆保留事件相距不足 gap 個交易日則捨棄
    keep, last = [], {}
    for r in df.sort_values(["code", "T"]).itertuples():
        i = idx[(r.code, r.T)]
        if r.code in last and i - last[r.code] < gap:
            continue
        last[r.code] = i
        keep.append(r.Index)
    df = df.loc[keep].sort_values(["T", "code"]).reset_index(drop=True)
    df["chart_id"] = [chart_id(c, t) for c, t in zip(df["code"], df["T"])]
    df["year"] = df["T"].str[:4]
    return df


# ---------------------------------------------------------------- 繪圖
def _window(px: pd.DataFrame, code: str, t: str, post: int) -> pd.DataFrame:
    g = px[px["code"] == code].reset_index(drop=True)
    i = int(g.index[g["date"] == t][0])
    w = g.iloc[i - WARM:i + post + 1].copy().reset_index(drop=True)
    # 向後還原（只用窗內事件）：事件日之前價格乘上其後係數；以 T 收盤 = 100 正規化
    later = w["factor"][::-1].cumprod()[::-1]
    w["adj"] = later / w["factor"]
    for k in ("open", "high", "low", "close"):
        w[k] = w[k] * w["adj"]
    base = w.loc[WARM, "close"]
    for k in ("open", "high", "low", "close"):
        w[k] = w[k] / base * 100
    for n in EMA_COLORS:
        w[f"ema{n}"] = w["close"].ewm(span=n, adjust=False).mean()
    v = w["volume"].astype(float) / 1e6
    w["vol_m"] = v
    for n in VOL_MA:
        w[f"vma{n}"] = v.rolling(n, min_periods=1).mean()
    w["x"] = np.arange(len(w)) - WARM
    return w.iloc[WARM - PRE:].reset_index(drop=True)


def _setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for name in ("Noto Sans CJK TC", "Noto Sans CJK JP", "WenQuanYi Zen Hei"):
        if any(name in f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _axes(plt, fig, right_panel):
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
        a.spines["right"].set_color("#2c3a4f")
    plt.setp(ax.get_xticklabels(), visible=False)
    return ax, av


def _candles(ax, av, w):
    up = w["close"] >= w["open"]
    col = np.where(up, UP, DOWN)
    ax.vlines(w["x"], w["low"], w["high"], color=col, lw=0.9, zorder=2)
    body_lo = np.minimum(w["open"], w["close"])
    body_h = np.maximum(np.abs(w["close"] - w["open"]), 0.05)
    ax.bar(w["x"], body_h, bottom=body_lo, width=0.62, color=col, zorder=3)
    for n, c in EMA_COLORS.items():
        ax.plot(w["x"], w[f"ema{n}"], color=c, lw=1.0, label=f"EMA{n}", zorder=4)
    av.bar(w["x"], w["vol_m"], width=0.62, color=col)
    for n, c in VOL_MA.items():
        av.plot(w["x"], w[f"vma{n}"], color=c, lw=1.1)
    leg = ax.legend(loc="upper left", ncol=5, fontsize=9, frameon=True, bbox_to_anchor=(0, 1.1))
    leg.get_frame().set_facecolor(BG)
    leg.get_frame().set_edgecolor("#2c3a4f")
    for t in leg.get_texts():
        t.set_color(SUB)
    ax.set_ylabel("T 日股價 = 100", color=SUB, fontsize=10)
    av.set_ylabel("量（百萬股）", color=SUB, fontsize=10)


def _xticks(av, post):
    ticks = [-80, -60, -40, -20, 0] + ([20, 40] if post else [])
    av.set_xticks(ticks)
    av.set_xticklabels([("T" if t == 0 else (f"+{t}" if t > 0 else str(t))) for t in ticks])
    av.set_xlim(-PRE - 1, (POST if post else 0) + 1)


def render_blind(px, case, path: Path):
    plt = _setup()
    w = _window(px, case["code"], case["T"], 0)
    fig = plt.figure(figsize=(16, 9), dpi=100, facecolor=BG)
    fig.text(0.067, 0.92, f"{case['chart_id']} ・ 匿名盲看 ・ 僅顯示訊號 T 日以前", color=TXT, fontsize=19, weight="bold")
    fig.text(0.067, 0.885, "請先觀察價格整理、量能／放量、EMA 斜率與結構；作答後再開啟複盤圖。", color=SUB, fontsize=10)
    ax, av = _axes(plt, fig, False)
    _candles(ax, av, w)
    for a in (ax, av):
        a.axvline(0, color="#c9d2de", ls=":", lw=1)
    _xticks(av, False)
    fig.text(0.055, 0.055, FOOT, color=SUB, fontsize=8.5)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=BG, dpi=100)
    plt.close(fig)


def render_reveal(px, case, path: Path):
    plt = _setup()
    w = _window(px, case["code"], case["T"], POST)
    fig = plt.figure(figsize=(16, 9), dpi=100, facecolor=BG)
    fig.text(0.055, 0.92, f"{case['chart_id']} ・ {case['code']} ・ T={case['T']} ・ 複盤", color=TXT, fontsize=19, weight="bold")
    fig.text(0.055, 0.885, f"T+1 開盤假設進場 ・ 初始停損 = T 日最低價 ・ T+40 歷史路徑（價格依官方除權息還原，研究用途）",
             color=SUB, fontsize=10)
    ax, av = _axes(plt, fig, True)
    _candles(ax, av, w)
    for a in (ax, av):
        a.axvspan(0.5, POST + 1, color="#16243a", alpha=0.55, zorder=0)
        a.axvline(0, color="#c9d2de", ls=":", lw=1)
    # 進場 = 圖上 T+1 開盤（已還原、正規化）；停損與目標按原始價格比例換算到同一口徑
    e = w.loc[w["x"] == 1, "open"].iloc[0]
    s = e * case["initial_stop"] / case["entry"]
    tgt = e + 2 * (e - s)
    ax.axhline(e, color="#e8b730", ls="--", lw=0.9)
    ax.axhline(s, color="#e5485f", ls="--", lw=0.9)
    ax.axhline(tgt, color="#18a589", ls="--", lw=0.9)
    for y, label, c, va in ((e, "進場", "#e8b730", "bottom"), (s, "初停損", "#e5485f", "top"),
                            (tgt, "2R 目標", "#18a589", "bottom")):
        ax.text(-PRE + 0.5, y, label, color=c, fontsize=9, ha="left", va=va)
    _xticks(av, True)
    # 右側結果面板
    x0 = 0.75
    fig.text(x0, 0.80, "結果對照", color=TXT, fontsize=14, weight="bold")
    rows = [("初始風險 R0", f"{case['R0_pct']:.2f}%"),
            ("達 2R", f"第 {case['days_to_target']} 日"),
            ("達 2R 前最大回撤", f"{case['dd_before_target_R']:+.2f}R"),
            ("40 日內最高", f"{case['max_R']:+.2f}R（第 {case['max_R_day']} 日）"),
            ("T+5 收盤", f"{case['ret_T5']:+.1f}%"),
            ("T+10 收盤", f"{case['ret_T10']:+.1f}%"),
            ("T+20 收盤", f"{case['ret_T20']:+.1f}%"),
            ("T+40 收盤", f"{case['ret_T40']:+.1f}%"),
            ("爆量倍數", f"{case['ratio']:.1f}x")]
    for k, (a, b) in enumerate(rows):
        y = 0.745 - k * 0.046
        fig.text(x0, y, a, color=SUB, fontsize=11)
        color = UP if b.startswith("+") else (DOWN if b.startswith("-") else TXT)
        fig.text(0.985, y, b, color=color, fontsize=11, ha="right", weight="bold")
    fig.text(x0, 0.27, f"研究分類：成功案例（≥2R）", color=TXT, fontsize=13, weight="bold")
    fig.text(x0, 0.225, "後續曾跌破初始停損" if case["stopped_later"] else "40 日內未跌破初始停損", color=SUB, fontsize=10.5)
    fig.text(x0, 0.185, "報酬未扣交易成本；非正式策略績效", color=SUB, fontsize=9)
    fig.text(0.055, 0.055, FOOT, color=SUB, fontsize=8.5)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=BG, dpi=100)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--data", required=True)
    s.add_argument("--events", required=True)
    s.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    s.add_argument("--out", required=True)
    s.add_argument("--stop-rule", default="Tlow")
    r = sub.add_parser("render")
    r.add_argument("--data", required=True)
    r.add_argument("--cases", required=True)
    r.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    r.add_argument("--out", required=True)
    r.add_argument("--ids", nargs="*")
    a = ap.parse_args()
    px = load_prices(Path(a.data), Path(a.factors))
    if a.cmd == "select":
        ev = pd.read_parquet(a.events)
        ev = ev[ev["liquid"] & ev["clean"]]
        df = select_cases(px, ev, a.stop_rule)
        df.to_parquet(a.out, index=False)
        print(len(df), "cases")
        print(df.groupby("year").size().to_string())
        return
    cases = pd.read_parquet(a.cases)
    if a.ids:
        cases = cases[cases["chart_id"].isin(a.ids)]
    out = Path(a.out)
    for c in cases.to_dict("records"):
        render_blind(px, c, out / "blind" / f"{c['chart_id']}_blind_v2.png")
        render_reveal(px, c, out / "reveal" / f"{c['chart_id']}_reveal_v2.png")
    print(len(cases), "rendered")


if __name__ == "__main__":
    main()
