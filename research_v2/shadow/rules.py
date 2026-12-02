"""影子掃描：規則判斷（規格 docs/superpowers/specs/2026-12-02-shadow-scan-design.md）。

條件計算全部重用 research_v2/mainline 的同一套函式（事件、旗標、特徵、大盤狀態），分段一律左開右閉，與研究一致。
"""
import numpy as np
import pandas as pd

from research_v2.mainline.events import build_events, prepare_panel
from research_v2.mainline.features import market_features, pit_adjusted, stock_features
from research_v2.qa_rules import tick_of


def _snap(x: np.ndarray) -> np.ndarray:
    """Yahoo 價格常有浮點誤差（23.4500007），對齊到台股升降單位，避免被資料品質規則誤判為「不在升降單位」。"""
    x = np.asarray(x, float)
    t = tick_of(np.where(np.isfinite(x), x, 0))
    return np.where(np.isfinite(x) & (x > 0), np.round(x / t) * t, x)

RULES = {
    "R1C1": "第一輪卡 1：位階 >80%、EMA20 乖離 5～10%、EMA20 五日上升 >2%；隔日開盤 ≤ 前收才買；停損 −10%／停利 +20%，最長 40 日",
    "R2A": "第二輪卡 A：大盤近 20 日跌 ≥5%、EMA20 五日下降 ≥2%；T 收盤限價；持有 30 日",
    "R2B": "第二輪卡 B：大盤空頭、收盤低於 EMA20 5% 以上；T 收盤限價；持有 30 日",
}


def frames_to_panel(frames: dict) -> pd.DataFrame:
    """{ticker: DataFrame(Open, High, Low, Close, Volume[, Adj Close])} → 研究格式的日 K 面板。
    有 Adj Close 時以「還原比 = Adj Close ÷ Close」換算公司行動係數；沒有則係數為 1（原始價）。"""
    rows = []
    for ticker, df in frames.items():
        if df is None or df.empty:
            continue
        d = df.sort_index()
        code = str(ticker).split(".")[0]
        out = pd.DataFrame({"code": code, "date": pd.DatetimeIndex(d.index).strftime("%Y-%m-%d"),
                            "open": _snap(d["Open"]), "high": _snap(d["High"]),
                            "low": _snap(d["Low"]), "close": _snap(d["Close"]),
                            "volume": d["Volume"].fillna(0).to_numpy(float).astype("int64")})
        out["money"] = (out["close"] * out["volume"]).astype("int64")
        if "Adj Close" in d:
            r = (d["Adj Close"] / d["Close"]).to_numpy(float)
            f = np.ones(len(r))
            f[1:] = r[:-1] / r[1:]
            f[~np.isfinite(f)] = 1.0
            out["factor"] = np.where(np.abs(f - 1) < 1e-6, 1.0, f)
        else:
            out["factor"] = 1.0
        rows.append(out)
    panel = pd.concat(rows, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
    # Yahoo 偶爾在休市日（颱風假等）放一筆全市場成交量 0 的 K 棒：超過一半股票量為 0 的日子整天刪除
    zero_share = (panel["volume"] <= 0).groupby(panel["date"]).mean()
    drop = sorted(zero_share[zero_share > 0.5].index)
    if drop:
        panel = panel[~panel["date"].isin(drop)].reset_index(drop=True)
    panel.attrs["dropped_dates"] = drop
    return panel


def funnel(panel: pd.DataFrame, asof: str) -> dict:
    """事件漏斗：asof 當日各關卡剩下的股票數，用來診斷「為什麼沒有訊號」。"""
    p = prepare_panel(panel[panel["date"] <= asof], None)
    ev = build_events(p, None)
    e = ev[ev["date"] == asof]
    out = {"stocks": int((p["date"] == asof).sum()), "spike_red": int(len(e))}
    liq = e[e["liquid"]]
    out["flags"] = {k.replace("win_F_", ""): int(liq[k].sum()) for k in liq.columns if k.startswith("win_F_")}
    day = p[p["date"] == asof]
    out["flag_rows_today"] = {k.replace("F_", ""): int(day[k].sum()) for k in p.columns if k.startswith("F_")}
    for k in ("liquid", "clean", "warm252", "first_in_20d"):
        e = e[e[k]]
        out[k] = int(len(e))
    out["final"] = out["first_in_20d"]
    return out


def signals_asof(panel: pd.DataFrame, taiex: pd.DataFrame | None, asof: str) -> pd.DataFrame:
    """回傳 asof 當日成立的訊號（rule, code, date, t_close, 條件數值, note）。taiex：date, close。"""
    cols = ["rule", "code", "date", "t_close", "pos252", "dev_ema20", "slope5", "mkt_ret20_tm1", "mkt_regime_tm1", "note"]
    p = panel[panel["date"] <= asof]
    if p.empty or asof not in set(p["date"]):
        return pd.DataFrame(columns=cols)
    p = prepare_panel(p, None)
    ev = build_events(p, None)
    ev = ev[(ev["date"] == asof) & ev["liquid"] & ev["clean"] & ev["warm252"] & ev["first_in_20d"]]
    if ev.empty:
        return pd.DataFrame(columns=cols)
    f = stock_features(pit_adjusted(p), ev.reset_index(drop=True))
    note = ""
    if taiex is not None and asof in set(taiex["date"]):
        f = f.merge(market_features(taiex[taiex["date"] <= asof]), on="date", how="left")
    else:
        f["mkt_ret20_tm1"], f["mkt_regime_tm1"] = np.nan, None
        note = "加權指數缺當日資料，R2A／R2B 未判斷"
    out = []
    for _, r in f.iterrows():
        hits = []
        if r["pos252_t"] > 80 and 5 < r["dev_ema20_t"] <= 10 and r["ema20_slope5_t"] > 2:
            hits.append("R1C1")
        if pd.notna(r.get("mkt_ret20_tm1")) and r["mkt_ret20_tm1"] <= -5 and r["ema20_slope5_t"] <= -2:
            hits.append("R2A")
        if r.get("mkt_regime_tm1") == "bear" and r["dev_ema20_t"] <= -5:
            hits.append("R2B")
        for h in hits:
            out.append({"rule": h, "code": r["code"], "date": asof, "t_close": float(p.loc[r["row"], "close"]),
                        "pos252": r["pos252_t"], "dev_ema20": r["dev_ema20_t"], "slope5": r["ema20_slope5_t"],
                        "mkt_ret20_tm1": r.get("mkt_ret20_tm1"), "mkt_regime_tm1": r.get("mkt_regime_tm1"),
                        "note": note})
    return pd.DataFrame(out, columns=cols)
