"""V2 資料驗收：以「排除規則＋影響量化」取代逐列官方佐證。

輸入 build_dataset.py 產生的 stock_daily.parquet（及可選的輔助資料），輸出：
- row_flags.parquet：每個 (code, date) 的問題旗標
- qa_report.json / qa_report.md：每條規則影響的列數、股票數、爆量事件數（逐年）

規則（列層級）
  F_NO_TRADE      量為 0（無成交、停牌或冷門）
  F_ZERO_PRICE    有量但任一價格為 0（只有零股／鉅額等）
  F_OHLC          高低價與開收價矛盾
  F_OFF_TICK      價格不在台股升降單位上（興櫃等非集中市場價格）
  F_LIMIT         收盤或開盤相對前一列收盤變動 >10.5%（漲跌幅限制外：公司行動、重新掛牌或資料錯誤）
  F_GAP           與前一列之間缺少市場交易日（缺列）
  F_EMERGING      位於「近 20 列有 >20% 收盤價不在升降單位」的區段（推定興櫃期間）
宇宙限制
  只保留 4 位數、首碼 1–9 的普通股代碼；排除 91xx 存託憑證。
事件
  爆量：當日量 ÷ max(前 1 日量, 前 5 日均量, 前 60 日均量) 中任一 ≥2（分母不含當日）、收紅（close>open）、
  至少 61 列歷史。另以前 5 日均量 ≥1,000,000 股標記「流動性事件」（與正式掃描器門檻一致）。
  事件觀察窗 T−80～T+40（以該股自身列序）內有任何旗標即排除。
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

FLAGS = ["F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC", "F_OFF_TICK", "F_LIMIT", "F_GAP", "F_EMERGING"]
PRE, POST = 80, 40
LIMIT = 0.105


def ordinary(code: pd.Series) -> pd.Series:
    return code.str.fullmatch(r"[1-9]\d{3}") & ~code.str.startswith("91")


def tick_of(p: np.ndarray) -> np.ndarray:
    return np.select([p < 10, p < 50, p < 100, p < 500, p < 1000], [0.01, 0.05, 0.1, 0.5, 1.0], 5.0)


def off_tick(p: np.ndarray) -> np.ndarray:
    t = tick_of(p)
    q = np.round(p / t)
    return (p > 0) & (np.abs(q * t - p) > 1e-6)


def flag_rows(df: pd.DataFrame, calendar: list[str] | None, actions: pd.DataFrame | None = None) -> pd.DataFrame:
    df = df.sort_values(["code", "date"]).reset_index(drop=True)
    o, h, l, c, v = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    f = pd.DataFrame(index=df.index)
    f["F_NO_TRADE"] = v <= 0
    f["F_ZERO_PRICE"] = (v > 0) & (np.minimum.reduce([o, h, l, c]) <= 0)
    pos = np.minimum.reduce([o, h, l, c]) > 0
    f["F_OHLC"] = pos & ((h < np.maximum.reduce([o, l, c]) - 1e-9) | (l > np.minimum.reduce([o, h, c]) + 1e-9))
    f["F_OFF_TICK"] = (v > 0) & (off_tick(o) | off_tick(h) | off_tick(l) | off_tick(c))
    same = df["code"].eq(df["code"].shift())
    pc = df["close"].shift().where(same)
    valid = same & (pc > 0) & pos
    f["F_LIMIT"] = valid & (((df["close"] / pc - 1).abs() > LIMIT) | ((df["open"] / pc - 1).abs() > LIMIT))
    df["limit_explained"] = False
    if actions is not None and len(actions):
        # 官方公司行動事件日：以參考價取代前收盤重算漲跌幅；仍在限制內即視為已解釋
        a = actions.groupby(["code", "date"], as_index=False)["factor"].prod()
        m = df[["code", "date"]].merge(a, on=["code", "date"], how="left")["factor"].to_numpy()
        ref = pc * m
        ok = ~np.isnan(m) & ((df["close"] / ref - 1).abs() <= LIMIT) & ((df["open"] / ref - 1).abs() <= LIMIT)
        df["limit_explained"] = (f["F_LIMIT"] & ok).to_numpy()
        f["F_LIMIT"] = f["F_LIMIT"] & ~ok
    if calendar:
        idx = {d: i for i, d in enumerate(calendar)}
        ci = df["date"].map(idx)
        f["F_GAP"] = same & ((ci - ci.shift()) > 1)
        df["off_calendar"] = ci.isna()
    else:
        f["F_GAP"] = False
        df["off_calendar"] = False
    ct = pd.Series(f["F_OFF_TICK"].to_numpy() & (v > 0), index=df.index).astype(float)
    frac = ct.groupby(df["code"]).transform(lambda s: s.rolling(20, min_periods=5, center=True).mean())
    f["F_EMERGING"] = (frac > 0.2).to_numpy()
    return pd.concat([df, f], axis=1)


def events(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("code", sort=False)
    v = df["volume"].astype(float).where(df["volume"] > 0, 0.0)
    prev1 = g["volume"].shift(1).astype(float)
    avg5 = v.groupby(df["code"]).transform(lambda s: s.shift(1).rolling(5).mean())
    avg60 = v.groupby(df["code"]).transform(lambda s: s.shift(1).rolling(60).mean())
    n = g.cumcount()
    ratio = np.fmax.reduce([v / prev1.where(prev1 > 0), v / avg5.where(avg5 > 0), v / avg60.where(avg60 > 0)])
    is_ev = (n >= 60) & (ratio >= 2) & (df["close"] > df["open"]) & (df["open"] > 0) & (avg60 > 0)
    anyflag = df[FLAGS].any(axis=1).astype(int)
    # 窗格內旗標數：以每股列序做前後滾動和
    win = anyflag.groupby(df["code"]).transform(
        lambda s: s[::-1].rolling(POST + 1, min_periods=1).sum()[::-1] + s.rolling(PRE + 1, min_periods=1).sum() - s)
    per_flag = {}
    for k in FLAGS:
        s0 = df[k].astype(int)
        per_flag[k] = s0.groupby(df["code"]).transform(
            lambda s: s[::-1].rolling(POST + 1, min_periods=1).sum()[::-1] + s.rolling(PRE + 1, min_periods=1).sum() - s) > 0
    out = df.loc[is_ev, ["code", "date"]].copy()
    out["ratio"] = ratio[is_ev]
    out["liquid"] = (avg5 >= 1_000_000)[is_ev].to_numpy()
    out["clean"] = (win[is_ev] == 0).to_numpy()
    for k in FLAGS:
        out["win_" + k] = per_flag[k][is_ev].to_numpy()
    out["year"] = out["date"].str[:4]
    return out


def summarize(df, ev):
    rep = {"rows": int(len(df)), "codes": int(df["code"].nunique()),
           "limit_explained_by_official_actions": int(df["limit_explained"].sum()),
           "off_calendar_rows": int(df["off_calendar"].sum()), "row_flags": {}, "events": {}}
    for k in FLAGS:
        rep["row_flags"][k] = {"rows": int(df[k].sum()), "codes": int(df.loc[df[k], "code"].nunique())}
    for name, sub in (("all", ev), ("liquid", ev[ev["liquid"]])):
        r = {"events": int(len(sub)), "clean": int(sub["clean"].sum()),
             "excluded": int((~sub["clean"]).sum()),
             "excluded_pct": round(100 * float((~sub["clean"]).mean()), 2) if len(sub) else None,
             "excluded_by_flag": {k: int(sub["win_" + k].sum()) for k in FLAGS}, "by_year": {}}
        for y, s in sub.groupby("year"):
            r["by_year"][y] = {"events": int(len(s)), "excluded": int((~s["clean"]).sum()),
                               "excluded_pct": round(100 * float((~s["clean"]).mean()), 2)}
        rep["events"][name] = r
    return rep


def markdown(rep):
    L = [f"# V2 資料驗收報告", "", f"- 普通股列數 {rep['rows']:,}，代碼 {rep['codes']:,}；不在市場交易日的列 {rep['off_calendar_rows']:,}",
         f"- 漲跌幅超限但可由官方除權息／減資／面額變更參考價解釋（不排除，回測以調整係數還原）：{rep['limit_explained_by_official_actions']:,} 列", "",
         "## 列層級旗標", "", "| 旗標 | 列數 | 股票數 |", "|---|---:|---:|"]
    for k, v in rep["row_flags"].items():
        L.append(f"| {k} | {v['rows']:,} | {v['codes']:,} |")
    for name, r in rep["events"].items():
        L += ["", f"## 爆量事件（{'全部' if name == 'all' else '流動性：前5日均量≥100萬股'}）", "",
              f"事件 {r['events']:,}，乾淨 {r['clean']:,}，排除 {r['excluded']:,}（{r['excluded_pct']}%）", "",
              "| 觸發旗標（可重疊） | 排除事件 |", "|---|---:|"]
        for k, v in r["excluded_by_flag"].items():
            L.append(f"| {k} | {v:,} |")
        L += ["", "| 年 | 事件 | 排除 | 排除% |", "|---|---:|---:|---:|"]
        for y, s in r["by_year"].items():
            L.append(f"| {y} | {s['events']:,} | {s['excluded']:,} | {s['excluded_pct']} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="build_dataset 輸出目錄")
    ap.add_argument("--out", required=True)
    ap.add_argument("--actions", help="corporate_actions.parquet（可選）")
    a = ap.parse_args()
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(data / "stock_daily.parquet")
    df = df[ordinary(df["code"])].drop_duplicates(["code", "date"])
    cal = None
    taiex = data / "supplementary" / "finmind_TaiwanStockPrice_TAIEX.json"
    if taiex.is_file():
        cal = sorted({r["date"] for r in json.loads(taiex.read_bytes())["data"]})
    actions = pd.read_parquet(a.actions) if a.actions else None
    df = flag_rows(df, cal, actions)
    ev = events(df)
    rep = summarize(df, ev)
    rep["calendar_source"] = "FinMind TAIEX" if cal else "none (F_GAP 未計)"
    df[["code", "date", *FLAGS, "off_calendar", "limit_explained"]].to_parquet(out / "row_flags.parquet", index=False)
    ev.to_parquet(out / "events.parquet", index=False)
    (out / "qa_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    (out / "qa_report.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
