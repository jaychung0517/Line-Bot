"""V2 公司行動：證交所／櫃買中心官方除權息與減資結果表 → 報酬調整係數。

來源（皆為公開查詢頁的 JSON，每年一次請求，原始回應存檔並記 SHA256）
  TWSE 除權除息計算結果表 TWT49U        rwd/zh/exRight/TWT49U
  TPEx 除權除息計算結果表 exDailyQ      www/zh-tw/bulletin/exDailyQ
  TWSE 減資恢復買賣參考價格 TWTAUU       rwd/zh/reducation/TWTAUU
  TPEx 減資恢復買賣參考價格 revivt       www/zh-tw/bulletin/revivt
  FinMind 面額變更 TaiwanStockParValueChange、分割 TaiwanStockSplitPrice（build_dataset 已抓）

調整係數 factor = 官方參考價 ÷ 事件前一交易日收盤價。持有期跨過事件日時，
事件日之前的價格乘上 factor 即與事件後價格可比（向後還原），等同把配息配股、減資退款視為持有人價值。

用法
  python -m research_v2.corporate_actions fetch --raw DIR
  python -m research_v2.corporate_actions build --raw DIR --data V2DATA --out OUT
"""
import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

YEARS = range(2016, 2027)
END = "2026-11-30"
SOURCES = {
    "twse_exright": "https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={y}0101&endDate={e}&response=json",
    "tpex_exright": "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate={y}/01/01&endDate={es}&response=json",
    "twse_reduction": "https://www.twse.com.tw/rwd/zh/reducation/TWTAUU?startDate={y}0101&endDate={e}&response=json",
    "tpex_reduction": "https://www.tpex.org.tw/www/zh-tw/bulletin/revivt?startDate={y}/01/01&endDate={es}&response=json",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 research-v2"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            json.loads(b)
            return b
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            time.sleep(30 * (i + 1))
    raise RuntimeError("fetch failed: " + url)


def fetch(raw: Path):
    raw.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, tpl in SOURCES.items():
        for y in YEARS:
            f = raw / f"{name}_{y}.json"
            if not f.is_file():
                end = f"{y}-12-31" if y < 2026 else END
                url = tpl.format(y=y, e=end.replace("-", ""), es=end.replace("-", "/"))
                f.write_bytes(get(url))
                time.sleep(6)  # 對官方網站保持低頻率（過快會被暫時封鎖）
            b = f.read_bytes()
            manifest[f.name] = {"sha256": sha(b), "bytes": len(b)}
    (raw / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def roc_date(s: str) -> str:
    d = re.sub(r"\D", "", s)
    y, m, dd = (int(d[:-4]), d[-4:-2], d[-2:])
    return f"{y + 1911}-{m}-{dd}"


def num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return np.nan


def table(b):
    j = json.loads(b)
    if "tables" in j:
        t = j["tables"][0] if j["tables"] else {"fields": [], "data": []}
    else:
        t = j
    return t.get("fields") or [], t.get("data") or []


def parse(raw: Path, sup: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(raw.glob("*_20*.json")):
        name = f.stem.rsplit("_", 1)[0]
        fields, data = table(f.read_bytes())
        ix = {k: i for i, k in enumerate(fields)}
        for r in data:
            if name == "twse_exright":
                rows.append(("twse", "dividend", r[ix["股票代號"]], roc_date(r[ix["資料日期"]]),
                             num(r[ix["除權息前收盤價"]]), num(r[ix["除權息參考價"]]), r[ix["權/息"]], f.name))
            elif name == "tpex_exright":
                rows.append(("tpex", "dividend", r[ix["代號"]], roc_date(r[ix["除權息日期"]]),
                             num(r[ix["除權息前收盤價"]]), num(r[ix["除權息參考價"]]), r[ix["權/息"]], f.name))
            elif name == "twse_reduction":
                rows.append(("twse", "reduction", r[ix["股票代號"]], roc_date(r[ix["恢復買賣日期"]]),
                             num(r[ix["停止買賣前收盤價格"]]), num(r[ix["恢復買賣參考價"]]), r[ix["減資原因"]], f.name))
            elif name == "tpex_reduction":
                rows.append(("tpex", "reduction", r[ix["股票代號"]], roc_date(r[ix["恢復買賣日期"]]),
                             num(r[ix["最後交易日之收盤價格"]]), num(r[ix["減資恢復買賣開始日參考價格"]]),
                             r[ix["減資原因"]], f.name))
    pv = sup / "finmind_TaiwanStockParValueChange.json"
    if pv.is_file():
        for r in json.loads(pv.read_bytes())["data"]:
            rows.append(("", "par_value", r["stock_id"], r["date"], r["before_close"], r["after_ref_close"], "面額變更",
                         pv.name))
    sp = sup / "finmind_TaiwanStockSplitPrice.json"
    if sp.is_file():
        for r in json.loads(sp.read_bytes())["data"]:
            rows.append(("", "split", r["stock_id"], r["date"], r["before_price"], r["after_price"], r["type"], sp.name))
    ev = pd.DataFrame(rows, columns=["market", "kind", "code", "date", "prev_close", "ref_price", "detail", "source"])
    ev["code"] = ev["code"].str.strip()
    ev = ev[(ev["prev_close"] > 0) & (ev["ref_price"] > 0)].copy()
    ev["factor"] = ev["ref_price"] / ev["prev_close"]
    # 面額變更與分割可能在兩個來源重複；同股同日同係數只留一筆
    ev["fkey"] = ev["factor"].round(6)
    ev = ev.sort_values(["code", "date", "kind"]).drop_duplicates(["code", "date", "fkey"]).drop(columns="fkey")
    return ev.reset_index(drop=True)


def cross_check(ev: pd.DataFrame, px: pd.DataFrame, calendar: list[str] | None = None) -> pd.DataFrame:
    """每個事件對照我們的行情：事件日前最後一列收盤 vs 官方「前收盤價」，事件日是否有列。"""
    px = px[["code", "date", "close", "volume"]].sort_values(["code", "date"])
    out = []
    by = {c: g for c, g in px.groupby("code", sort=False)}
    for r in ev.itertuples():
        g = by.get(r.code)
        if g is None:
            out.append((None, np.nan, False))
            continue
        before = g[g["date"] < r.date]
        before = before[before["close"] > 0]
        last = before.iloc[-1] if len(before) else None
        out.append((None if last is None else last["date"], np.nan if last is None else last["close"],
                    bool((g["date"] == r.date).any())))
    ev = ev.copy()
    ev["our_prev_date"] = [o[0] for o in out]
    ev["our_prev_close"] = [o[1] for o in out]
    ev["event_row"] = [o[2] for o in out]
    ev["in_data"] = ev["our_prev_date"].notna()
    ev["prev_close_match"] = ev["in_data"] & (np.abs(ev["our_prev_close"] - ev["prev_close"]) < 0.0051)
    # 可比對：事件日在資料期間內，且我們有「事件前一個交易日」那一列（減資停牌、缺列不算）
    last = px["date"].max()
    if calendar:
        prev = {calendar[i]: calendar[i - 1] for i in range(1, len(calendar))}
        ev["comparable"] = ev["in_data"] & (ev["date"] <= last) & (ev["our_prev_date"] == ev["date"].map(prev))
    else:
        ev["comparable"] = ev["in_data"] & (ev["date"] <= last)
    return ev


def adjust_factors(ev: pd.DataFrame) -> pd.DataFrame:
    """每股每事件日的係數（同日多事件相乘）。"""
    return ev.groupby(["code", "date"], as_index=False)["factor"].prod()


def adjusted_prices(px: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """向後還原價格：事件日之前的價格乘上其後所有事件係數（事件日當天起不調整）。

    回傳 code/date/adj（還原倍數）及 adj_open/adj_high/adj_low/adj_close；型態判斷仍用原始價，
    報酬計算用還原價。"""
    cols = [c for c in ("open", "high", "low", "close") if c in px.columns]
    df = px[["code", "date", *cols]].merge(factors, on=["code", "date"], how="left")
    df["factor"] = df["factor"].fillna(1.0)
    df = df.sort_values(["code", "date"]).reset_index(drop=True)
    later = df.groupby("code")["factor"].transform(lambda s: s[::-1].cumprod()[::-1])
    df["adj"] = later / df["factor"]  # 只乘「之後」日期的事件
    for c in cols:
        df["adj_" + c] = df[c] * df["adj"]
    return df.drop(columns=["factor"])


def report(ev: pd.DataFrame) -> str:
    L = ["# V2 公司行動資料（官方除權息／減資結果表）", "",
         "「可比對」＝事件日在行情資料期間內，且行情有事件前一個交易日那一列；比對該列收盤與官方「前收盤價」。", "",
         "| 類型 | 官方事件 | 代碼在行情內 | 可比對 | 收盤與官方一致 | 一致率 |", "|---|---:|---:|---:|---:|---:|"]

    def row(k, g):
        c = g[g["comparable"]]
        m = int(c["prev_close_match"].sum())
        return f"| {k} | {len(g):,} | {int(g['in_data'].sum()):,} | {len(c):,} | {m:,} | {100 * m / len(c) if len(c) else 0:.2f}% |"
    for k, g in ev.groupby("kind"):
        L.append(row(k, g))
    L.append(row("合計", ev))
    L += ["", "逐年事件數", "", "| 年 | 除權息 | 減資 | 面額變更／分割 |", "|---|---:|---:|---:|"]
    ev = ev.assign(year=ev["date"].str[:4])
    for y, g in ev.groupby("year"):
        L.append(f"| {y} | {(g.kind == 'dividend').sum():,} | {(g.kind == 'reduction').sum():,} | "
                 f"{g.kind.isin(['par_value', 'split']).sum():,} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--raw", required=True)
    b = sub.add_parser("build")
    b.add_argument("--raw", required=True)
    b.add_argument("--data", required=True)
    b.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "fetch":
        m = fetch(Path(a.raw))
        print(f"{len(m)} files")
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    data = Path(a.data)
    ev = parse(Path(a.raw), data / "supplementary")
    px = pd.read_parquet(data / "stock_daily.parquet", columns=["code", "date", "close", "volume"])
    tx = data / "supplementary" / "finmind_TaiwanStockPrice_TAIEX.json"
    cal = sorted({r["date"] for r in json.loads(tx.read_bytes())["data"]}) if tx.is_file() else None
    ev = cross_check(ev, px, cal)
    ev.to_parquet(out / "corporate_actions.parquet", index=False)
    adjust_factors(ev).to_parquet(out / "adj_factors.parquet", index=False)
    md = report(ev)
    (out / "corporate_actions_report.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
