"""疊加上限 × 整組停損研究。

    python -m gold_grid.layer_stop_study

每種資金管理（A 指標原樣、B 加碼×2 整組+6、C 等量 整組+6）都試：
- 疊加上限 3 / 4 / 5 層
- 整組停損：不設，或每 0.01 起始手虧 10 / 20 / 30 / 50 / 100 美元就整組平倉
- 交易時段：全天、亞洲、歐洲、美洲、會員時段（台灣 07–23 點），盤外照常管理或盤末全部平倉

為了避免「從幾百種組合裡挑最好的」造成的偏誤，另外做樣本外檢驗：
只用上半年（1–6 月）挑出最好的組合，再看它們在下半年（7–12 月）的表現。

產出（gold_grid/reports/）：layer_stop_grid.csv、LAYER_STOP_REPORT.md
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from itertools import product

import numpy as np
import pandas as pd

from .backtest import BacktestConfig, run_backtest
from .data import load_bars
from .experiments import BIG, REPORT_DIR, md_table, month_starts
from .indicator import compute_signals

SPLIT = pd.Timestamp("2026-07-01", tz="UTC")
LAYERS = (3, 4, 5)
STOPS = (0.0, 10.0, 20.0, 30.0, 50.0, 100.0)
MONEY = {
    "A 指標原樣": dict(exit_mode="line"),
    "B 加碼×2、整組+6": dict(exit_mode="basket_usd", lot_multiplier=2.0),
    "C 等量、整組+6": dict(exit_mode="basket_usd"),
}
WINDOWS = {
    "全天": (dict(), ("open_only",)),
    "亞洲盤": (dict(sessions=("asia",)), ("open_only", "flatten")),
    "歐洲盤": (dict(sessions=("europe",)), ("open_only", "flatten")),
    "美洲盤": (dict(sessions=("us",)), ("open_only", "flatten")),
    "會員時段": (dict(trade_hours_utc=(23, 15)), ("open_only", "flatten")),
}
MODE_NAMES = {"open_only": "抱單跨盤", "flatten": "盤末平倉"}

_BARS: pd.DataFrame | None = None
_SIG: pd.DataFrame | None = None


def _init() -> None:
    global _BARS, _SIG
    _BARS = load_bars()
    _SIG = compute_signals(_BARS)


def jobs() -> list[tuple]:
    out = []
    for money, (win, (wkw, modes)), layers, stop in product(MONEY, WINDOWS.items(), LAYERS, STOPS):
        for mode in modes:
            out.append((money, win, mode, layers, stop))
    return out


def _cfg(key: tuple, equity: float) -> BacktestConfig:
    money, win, mode, layers, stop = key
    return BacktestConfig(initial_equity=equity, max_layers=layers, basket_stop_usd=stop,
                          session_mode=mode, **MONEY[money], **WINDOWS[win][0])


def _edge(key: tuple) -> dict:
    r = run_backtest(_BARS, _cfg(key, BIG), signals=_SIG)
    b = r.baskets
    net = float(r.equity.iloc[-1] - BIG)
    loss = -b.pnl[b.pnl < 0].sum()
    eq_split = float(r.equity.loc[:SPLIT].iloc[-1])  # 含浮動損益的淨值，上下半年分界
    hold = (b.close_ts - b.open_ts).dt.total_seconds() / 86400
    money, win, mode, layers, stop = key
    return {
        "資金管理": money, "時段": win, "盤外": MODE_NAMES[mode], "層數上限": layers,
        "整組停損": int(stop) if stop else "不設", "mode": mode, "stop": stop,
        "淨損益": round(net, 0), "上半年": round(eq_split - BIG, 0), "下半年": round(float(r.equity.iloc[-1]) - eq_split, 0),
        "組數": len(b), "每組平均": round(float(b.pnl.mean()), 2) if len(b) else 0.0,
        "勝率%": round(float((b.pnl > 0).mean()) * 100, 1) if len(b) else 0.0,
        "獲利因子": round(float(b.pnl[b.pnl > 0].sum() / loss), 2) if loss > 0 else np.inf,
        "停損次數": int((b.reason == "basket_stop").sum()),
        "盤末平倉次數": int((b.reason == "session_end").sum()),
        "最大回撤含浮虧": round(float((r.worst_equity - r.equity.cummax()).min()), 0),
        "最長持有天數": round(float(hold.max()), 1) if len(b) else 0.0,
        "期末未平倉浮動": round(net - float(b.pnl.sum()), 0),
    }


def _robust(key: tuple) -> dict:
    """本金 1,000 美元從每個月月初開始的爆倉次數，以及任一月份起都不被強平的最低本金。"""
    starts = month_starts(_BARS)

    def runs(eq0):
        for st in starts:
            yield run_backtest(_BARS.loc[st:], _cfg(key, eq0), signals=_SIG.loc[st:])

    blown = sum((r.blown_at is not None) for r in runs(1000.0))
    jan = run_backtest(_BARS, _cfg(key, 1000.0), signals=_SIG)

    def ok(eq0):
        return all(r.blown_at is None and r.stop_outs == 0 for r in runs(eq0))

    lo, hi = 100.0, 2_000.0
    while not ok(hi):
        lo, hi = hi, hi * 2
        if hi > BIG:
            hi = np.nan
            break
    while not np.isnan(hi) and hi - lo > max(100.0, hi * 0.03):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    ret = np.nan
    if not np.isnan(hi):
        r = run_backtest(_BARS, _cfg(key, hi), signals=_SIG)
        ret = (float(r.equity.iloc[-1]) / hi - 1) * 100
    return {"key": key, "1000美元爆倉": f"{blown}/{len(starts)}",
            "1000美元1月起報酬%": round((float(jan.equity.iloc[-1]) / 1000 - 1) * 100, 1),
            "最低本金": round(hi, -2) if not np.isnan(hi) else np.nan,
            "最低本金1月起報酬%": round(ret, 1) if not np.isnan(ret) else np.nan}


def pivot(res: pd.DataFrame, money: str, value: str = "淨損益") -> pd.DataFrame:
    d = res[res["資金管理"] == money].copy()
    d["欄"] = d["時段"] + "｜" + d["盤外"]
    d["列"] = d["層數上限"].astype(str) + "層／停損" + d["整組停損"].astype(str)
    order_cols = [f"{w}｜{MODE_NAMES[m]}" for w, (_, ms) in WINDOWS.items() for m in ms]
    order_rows = [f"{l}層／停損{s if s != '不設' else '不設'}" for l in LAYERS
                  for s in [("不設" if not x else int(x)) for x in STOPS]]
    p = d.pivot(index="列", columns="欄", values=value).reindex(index=order_rows, columns=order_cols)
    return p.astype(int).reset_index().rename(columns={"列": "層數／停損"})


def main() -> None:
    REPORT_DIR.mkdir(exist_ok=True)
    keys = jobs()
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1), initializer=_init) as ex:
        res = pd.DataFrame(list(ex.map(_edge, keys, chunksize=4)))
        res["key"] = keys
        # 全年賺錢、或上半年排名前 10（樣本外檢驗用）的組合，再做本金分析
        top_h1 = res.nlargest(10, "上半年")
        cand = res[(res["淨損益"] > 0)]
        need = list(dict.fromkeys(list(cand["key"]) + list(top_h1["key"])))
        rob = {d["key"]: d for d in ex.map(_robust, need)}
    for col in ("1000美元爆倉", "1000美元1月起報酬%", "最低本金", "最低本金1月起報酬%"):
        res[col] = [rob[k][col] if k in rob else np.nan for k in res["key"]]
    res.drop(columns=["key", "mode", "stop"]).to_csv(REPORT_DIR / "layer_stop_grid.csv", index=False, encoding="utf-8-sig")
    write_report(res)
    print((REPORT_DIR / "LAYER_STOP_REPORT.md").read_text())


def write_report(res: pd.DataFrame) -> None:
    show = ["資金管理", "時段", "盤外", "層數上限", "整組停損", "淨損益", "上半年", "下半年", "組數", "每組平均",
            "勝率%", "獲利因子", "停損次數", "最大回撤含浮虧", "最長持有天數", "1000美元爆倉", "1000美元1月起報酬%",
            "最低本金", "最低本金1月起報酬%"]
    pos = res[res["淨損益"] > 0].sort_values("淨損益", ascending=False)
    both = res[(res["上半年"] > 0) & (res["下半年"] > 0)]
    top_h1 = res.nlargest(10, "上半年")
    n = len(res)
    parts = [
        "# 疊加上限 × 整組停損研究（自動產生）", "",
        f"- 共 {n} 種組合；0.01 手起跳、點差 0.30 美元；資料 2026-01-04～2026-12-09",
        "- 淨損益用 100 萬本金跑全年（含期末未平倉的浮動損益），單位美元",
        "- 整組停損：每 0.01 起始手的整組虧損金額，碰到就整組平倉；之後同方向的下一個訊號重新開一組",
        "- 超過層數上限的加碼訊號直接略過", "",
        "## 1. 總覽", "",
        f"- 全年賺錢的組合：{len(pos)}/{n}",
        f"- 上半年、下半年都賺錢的組合：{len(both)}/{n}", "",
    ]
    for money in MONEY:
        parts += [f"### {money}：全年淨損益（列 = 層數上限／整組停損，欄 = 時段｜盤外處理）", "", md_table(pivot(res, money)), ""]
    parts += [
        "## 2. 全年賺錢的組合", "",
        "「最低本金」：從任何一個月月初開始都不會被強平的最低本金。", "",
        md_table(pos[show]) if len(pos) else "（沒有）", "",
        "## 3. 樣本外檢驗：用上半年挑，看下半年", "",
        "只看 1–6 月的淨損益挑出前 10 名，再看這些組合在 7–12 月的表現。", "",
        md_table(top_h1[show]), "",
        f"前 10 名下半年合計：{int(top_h1['下半年'].sum())} 美元（上半年合計 {int(top_h1['上半年'].sum())}）。", "",
    ]
    (REPORT_DIR / "LAYER_STOP_REPORT.md").write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    main()
