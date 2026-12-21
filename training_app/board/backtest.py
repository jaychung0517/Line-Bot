"""大盤策略頁：2016 起回測（研究引擎）與 K 線面板資料。

回測規則一律呼叫 research_index（combined_switch、simulate、metrics），這裡只負責抓資料、組欄位、轉成畫面用的 JSON。"""
from __future__ import annotations

import urllib.parse

import numpy as np
import pandas as pd

from research_index.engine import Costs, metrics, simulate
from research_index.instruments import daily_returns
from research_index.series import adjusted_etf
from research_index.strategies6 import combined_switch

from . import logic
from .data import _get

START = "2016-01-04"
API = "https://api.finmindtrade.com/api/v4/data"
INPUTS = {   # 鍵: (dataset, data_id, start_date)
    "taiex": ("TaiwanStockPrice", "TAIEX", "1999-01-01"),
    "tr": ("TaiwanStockTotalReturnIndex", "TAIEX", "2003-01-01"),
    "p50": ("TaiwanStockPrice", "0050", "2003-06-01"),
    "div50": ("TaiwanStockDividendResult", "0050", "2003-06-01"),
    "pl2": ("TaiwanStockPrice", "00631L", "2014-10-01"),
}
M_KEYS = ("cagr", "max_dd", "worst_year", "worst_year_label")


def fetch_inputs(end: str, token: str = "", getter=None) -> dict[str, pd.DataFrame]:
    """回測要的五份 FinMind 原始資料；任一份失敗或空就 raise。"""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    out = {}
    for key, (ds, sid, start) in INPUTS.items():
        q = urllib.parse.urlencode({"dataset": ds, "data_id": sid, "start_date": start, "end_date": end})
        try:
            rows = (getter or _get)(f"{API}?{q}", headers).get("data") or []
        except Exception as e:  # noqa: BLE001
            print(f"FinMind {ds} {sid} 失敗：{e}")
            rows = []
        if not rows:
            raise RuntimeError(f"回測資料取得失敗：{ds} {sid}")
        out[key] = pd.DataFrame(rows)
    return out


def _dedupe(t: pd.DataFrame, col: str) -> pd.DataFrame:
    t = t.copy()
    t["date"] = t["date"].astype(str).str[:10]
    return t[t[col] > 0].drop_duplicates("date").sort_values("date").reset_index(drop=True)


def build_series(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """同 research_index.series.build（不含台指期）：date, taiex_close, tr, etf50_adj, l2_adj, tx_cont。"""
    t = _dedupe(raw["taiex"], "close").rename(columns={"close": "taiex_close"})[["date", "taiex_close"]]
    ir = t.set_index("date")["taiex_close"].pct_change()
    tr = _dedupe(raw["tr"], "price").rename(columns={"price": "tr"})[["date", "tr"]]
    div = raw["div50"].copy()
    if len(div):
        div["date"] = div["date"].astype(str).str[:10]
    e50 = adjusted_etf(_dedupe(raw["p50"], "close"), div, ir, 1)
    l2 = adjusted_etf(_dedupe(raw["pl2"], "close"), None, ir, 2)
    df = t.merge(tr, on="date", how="left")
    df = df.merge(e50[["date", "adj"]].rename(columns={"adj": "etf50_adj"}), on="date", how="left")
    df = df.merge(l2[["date", "adj"]].rename(columns={"adj": "l2_adj"}), on="date", how="left")
    df["tx_cont"] = np.nan
    return df


def _yearly(d: list[str], eq: np.ndarray) -> dict[str, float]:
    g = pd.Series(eq, index=pd.Index(d).str[:4]).groupby(level=0).last()
    prev = g.shift().fillna(eq[0])
    return ((g / prev - 1) * 100).to_dict()


def _m(curve: pd.DataFrame) -> dict:
    m = metrics(curve)
    return {k: (str(m[k]) if k == "worst_year_label" else round(float(m[k]), 2)) for k in M_KEYS}


def run(series: pd.DataFrame, start: str = START) -> dict:
    """start 收盤投入 100 萬：B＋I＋底部 vs 長抱 0050（含息、不交易）。權益單位：萬。"""
    full = daily_returns(series)
    tgt, flags = combined_switch(full[["date", "taiex_close"]], kind="dd", x=25, bottom_lever=2.0)
    mask = (full["date"] >= start).to_numpy()
    if not mask.any():
        raise RuntimeError(f"回測資料沒有 {start} 以後的交易日")
    k0 = int(np.argmax(mask))
    init = ({k: float(tgt[k].iloc[k0 - 1]) for k in ("w_50", "w_l2", "w_cash")} if k0 > 0
            else {"w_50": 0.0, "w_l2": 0.0, "w_cash": 1.0})   # start 前一天的策略目標配置
    sub = full[mask].reset_index(drop=True)
    n = len(sub)
    cs = simulate(sub, tgt[mask].reset_index(drop=True), pd.Series(np.asarray(flags)[mask]), initial=init,
                  costs=Costs())
    bh = simulate(sub, pd.DataFrame({"w_50": np.ones(n), "w_l2": 0.0, "w_cash": 0.0, "w_tx": 0.0}),
                  pd.Series(np.zeros(n, bool)), initial={"w_50": 1.0}, costs=Costs())
    d = [str(x) for x in sub["date"]]
    es, eb = cs["equity"].to_numpy(float), bh["equity"].to_numpy(float)
    ys, yb = _yearly(d, es), _yearly(d, eb)
    return {"end": d[-1], "d": d,
            "s": np.round(es * 100, 2).tolist(), "b": np.round(eb * 100, 2).tolist(),
            "yr": {y: [round(float(ys[y]), 1), round(float(yb[y]), 1)] for y in ys},
            "m": {"s": _m(cs), "b": _m(bh)}}


def _ints(v) -> list:
    return [int(round(x)) if np.isfinite(x) else None for x in np.asarray(v, dtype=float)]


def kline_payload(hist: pd.DataFrame, st: pd.DataFrame, since: str = logic.SINCE) -> dict:
    """K 線面板：日 K、EMA20／60／200、每天曝險、調整點（{d, frm, to}）；since 以後。"""
    k = st[["date", "close", "ema20", "ema60", "ema200", "expo"]].merge(
        hist[["date", "open", "high", "low"]], on="date", how="left")
    k = k[k["date"] >= since].reset_index(drop=True)
    for c in ("open", "high", "low"):
        k[c] = k[c].fillna(k["close"])
    return {"d": [str(x) for x in k["date"]], "o": _ints(k["open"]), "h": _ints(k["high"]), "l": _ints(k["low"]),
            "c": _ints(k["close"]), "e20": _ints(k["ema20"]), "e60": _ints(k["ema60"]), "e200": _ints(k["ema200"]),
            "x": [round(float(x), 2) for x in k["expo"]],
            "chg": [{"d": c["d"], "frm": c["frm"], "to": c["to"]} for c in logic.changes(st, since)]}
