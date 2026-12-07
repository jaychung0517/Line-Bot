"""公司行動 → 還原係數（官方來源優先）。

係數 factor = 事件日參考價 ÷ 事件前一交易日收盤價（與 research_v2/corporate_actions.py 相同定義）。
持有人在事件日開盤前：股數 ÷ factor（等同把配息配股、減資退款以參考價再投入，財富不變）；
還原收盤價 adj_close_t = close_t ÷ 累積係數（事件日起累乘）。

來源
  官方：TWSE 除權息 TWT49U、TPEx 除權息 exDailyQ、TWSE 減資 TWTAUU（2011 起）、TPEx 減資 revivt
  FinMind：面額變更 TaiwanStockParValueChange、分割 TaiwanStockSplitPrice
  推定（官方減資表缺的年份）：股價跳空超過漲跌幅限制、無官方事件，且已發行股數在前後 90 天內減少 >= 5%
    → 參考價 = 前收盤 × 股數前 ÷ 股數後（假設無退還現金，保守）
  中性化：無股數證據、停牌 >= 3 個交易日後向上跳空 > 30% → 係數 = 當日收盤 ÷ 前收盤（當天報酬視為 0）
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd


def _roc(s: str) -> str:
    d = re.sub(r"\D", "", str(s))
    return f"{int(d[:-4]) + 1911}-{d[-4:-2]}-{d[-2:]}"


def _num(s) -> float:
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return np.nan


def _table(b: bytes):
    j = json.loads(b)
    t = (j["tables"][0] if j.get("tables") else {"fields": [], "data": []}) if "tables" in j else j
    return t.get("fields") or [], t.get("data") or []


COLS = {
    "twse_exright": ("twse", "dividend", "股票代號", "資料日期", "除權息前收盤價", "除權息參考價"),
    "tpex_exright": ("tpex", "dividend", "代號", "除權息日期", "除權息前收盤價", "除權息參考價"),
    "twse_reduction": ("twse", "reduction", "股票代號", "恢復買賣日期", "停止買賣前收盤價格", "恢復買賣參考價"),
    "tpex_reduction": ("tpex", "reduction", "股票代號", "恢復買賣日期", "最後交易日之收盤價格", "減資恢復買賣開始日參考價格"),
}


def official_events(official_dir: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(Path(official_dir).glob("*_20*.json")):
        name = f.stem.rsplit("_", 1)[0]
        if name not in COLS:
            continue
        mkt, kind, c_code, c_date, c_prev, c_ref = COLS[name]
        fields, data = _table(f.read_bytes())
        ix = {k: i for i, k in enumerate(fields)}
        if not data or c_code not in ix:
            continue
        # 除權息：優先用「減除股利參考價」（只扣配股配息，不含現金增資認購權；持有人不認購現增 → 保守）
        alt = ix.get("減除股利參考價") if kind == "dividend" else None
        for r in data:
            ref = _num(r[ix[c_ref]])
            if alt is not None:
                a = _num(r[alt])
                if a > 0:
                    ref = a
            rows.append((mkt, kind, str(r[ix[c_code]]).strip(), _roc(r[ix[c_date]]), _num(r[ix[c_prev]]),
                         ref, f.name))
    return pd.DataFrame(rows, columns=["market", "kind", "stock_id", "date", "prev_close", "ref_price", "source"])


def finmind_split_events(panel: dict) -> pd.DataFrame:
    rows = []
    for k, df in panel.items():
        if k.startswith("TaiwanStockParValueChange"):
            for r in df.itertuples():
                rows.append(("", "par_value", r.stock_id, r.date, r.before_close, r.after_ref_close, "FinMind"))
        if k.startswith("TaiwanStockSplitPrice"):
            for r in df.itertuples():
                rows.append(("", "split", r.stock_id, r.date, r.before_price, r.after_price, "FinMind"))
    return pd.DataFrame(rows, columns=["market", "kind", "stock_id", "date", "prev_close", "ref_price", "source"])


def infer_reductions(price: pd.DataFrame, shares: pd.DataFrame, known: pd.DataFrame,
                     limit_pre=0.07, limit_post=0.10, switch="2015-06-01") -> pd.DataFrame:
    """官方減資表沒有的年份：找跳空超過漲跌幅、當天無已知事件、股數前後明顯減少的日子。"""
    px = price[["stock_id", "date", "close"]].copy()
    px["date"] = pd.to_datetime(px["date"])
    px = px[px["close"] > 0].sort_values(["stock_id", "date"])
    px["prev"] = px.groupby("stock_id")["close"].shift()
    px["prev_date"] = px.groupby("stock_id")["date"].shift()
    lim = np.where(px["date"] < pd.Timestamp(switch), limit_pre, limit_post)
    cal = pd.DatetimeIndex(sorted(px["date"].unique()))
    px["halt_days"] = cal.searchsorted(px["date"]) - cal.searchsorted(px["prev_date"].fillna(px["date"])) - 1
    jump = px[(px["close"] / px["prev"] - 1) > lim + 0.005].copy()
    ka = factor_table(known.assign(factor=1.0), price)          # 已知事件對齊到恢復交易日
    kn = set(zip(ka["stock_id"], pd.to_datetime(ka["date"])))
    jump = jump[[(s, d) not in kn for s, d in zip(jump["stock_id"], jump["date"])]]
    sh = shares.copy()
    sh["date"] = pd.to_datetime(sh["date"])
    sh = sh.sort_values("date")
    # 官方減資前後 120 天內不再推定（避免官方事件與推定事件重複）
    kr = known[known["kind"].isin(["reduction", "par_value", "split"])].copy()
    kr["date"] = pd.to_datetime(kr["date"])
    kred = {k: v["date"].values for k, v in kr.groupby("stock_id")}
    rows, used = [], set()
    g = dict(tuple(sh.groupby("stock_id")))
    for r in jump.itertuples():
        kd = kred.get(r.stock_id)
        if kd is not None and (np.abs((kd - np.datetime64(r.date)) / np.timedelta64(1, "D")) <= 120).any():
            continue
        s = g.get(r.stock_id)
        before = s[s["date"] <= r.prev_date]["shares_issued"] if s is not None else pd.Series(dtype=float)
        after = s[(s["date"] > r.prev_date) & (s["date"] <= r.date + pd.Timedelta(days=90))]["shares_issued"] \
            if s is not None else pd.Series(dtype=float)
        if not before.empty and not after.empty:
            b, a = before.iloc[-1], after.min()          # 事件前最後股數 vs 事件後 90 天內最少股數
            key = (r.stock_id, after.idxmin())
            j, f = r.close / r.prev, b / a
            # 股數減少且跳空幅度與減資比例相符（0.8～1.25 倍；恢復交易首日以參考價計漲跌幅），同一次股數減少只用一次
            if a < b * 0.95 and f * 0.8 <= j <= f * 1.25 and key not in used:
                used.add(key)
                rows.append(("", "reduction_inferred", r.stock_id, r.date.strftime("%Y-%m-%d"), r.prev,
                             r.prev * b / a, "推定：跳空＋前後 90 天內股數減少"))
                continue
        # 無股數證據：停牌 >= 3 個交易日後、向上跳空 > 30% → 中性化（當天報酬視為 0，不讓疑似減資變成假獲利）
        if r.halt_days >= 3 and r.close / r.prev - 1 > 0.30:
            rows.append(("", "gap_neutralized", r.stock_id, r.date.strftime("%Y-%m-%d"), r.prev, r.close,
                         "中性化：停牌後大幅跳空，無官方事件"))
    return pd.DataFrame(rows, columns=["market", "kind", "stock_id", "date", "prev_close", "ref_price", "source"])


def all_events(panel: dict, official_dir: Path | None) -> pd.DataFrame:
    parts = [finmind_split_events(panel)]
    if official_dir and Path(official_dir).is_dir():
        parts.append(official_events(official_dir))
    ev = pd.concat([p for p in parts if not p.empty], ignore_index=True) if any(not p.empty for p in parts) else \
        pd.DataFrame(columns=["market", "kind", "stock_id", "date", "prev_close", "ref_price", "source"])
    if "shares" in panel:
        inf = infer_reductions(panel["price"], panel["shares"], ev)
        ev = pd.concat([ev, inf], ignore_index=True)
    ev = ev[(ev["prev_close"] > 0) & (ev["ref_price"] > 0)].copy()
    ev["factor"] = ev["ref_price"] / ev["prev_close"]
    ev["fkey"] = ev["factor"].round(6)
    ev = ev.sort_values(["stock_id", "date", "kind"]).drop_duplicates(["stock_id", "date", "fkey"]).drop(columns="fkey")
    return ev.reset_index(drop=True)


def factor_table(ev: pd.DataFrame, price: pd.DataFrame | None = None) -> pd.DataFrame:
    """每股每事件日的係數（同日多事件相乘）。
    給 price 時，事件日對齊到該股「當天或之後第一個有收盤價的交易日」（減資停牌期間的基準日 → 恢復交易日）。"""
    e = ev[["stock_id", "date", "factor"]].copy()
    e["date"] = pd.to_datetime(e["date"]).astype("datetime64[ns]")
    if price is not None:
        px = price.loc[price["close"] > 0, ["stock_id", "date"]].copy()
        px["date"] = pd.to_datetime(px["date"]).astype("datetime64[ns]")
        px = px.drop_duplicates().sort_values("date")
        px["tdate"] = px["date"]
        e = pd.merge_asof(e.sort_values("date"), px, on="date", by="stock_id", direction="forward")
        e["date"] = e["tdate"]
        e = e.dropna(subset=["date"]).drop(columns="tdate")
    f = e.groupby(["stock_id", "date"], as_index=False)["factor"].prod()
    return f


def dividend_factors_from_finmind(divres: pd.DataFrame) -> pd.DataFrame:
    """0050 等 ETF：用 FinMind TaiwanStockDividendResult（before_price、after_price）。"""
    d = divres[(divres["before_price"] > 0) & (divres["after_price"] > 0)].copy()
    d["factor"] = d["after_price"] / d["before_price"]
    d["date"] = pd.to_datetime(d["date"])
    return d[["stock_id", "date", "factor"]]
