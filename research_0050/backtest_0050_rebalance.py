"""台灣50(0050)換股事件回測。

問:如果完美預測誰會被納入/刪除,提前布局到生效日,扣成本後能不能贏 0050?

用法:
    python research_0050/backtest_0050_rebalance.py            # 真實資料
    python research_0050/backtest_0050_rebalance.py --selftest # 假資料自我測試
    選項:--fee-discount 0.6(手續費打 6 折) --slippage 0.001(每邊滑價)

資料:FinMind TaiwanStockPrice(未還原)+ 除權息、分割、減資自行還原。
     環境變數 FINMIND_TOKEN 可有可無(沒有時額度較少,程式會自動等待)。
輸出:research_0050/results/report.md、summary.csv、event_returns.csv
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
CACHE = HERE / "price_cache"
OUT = HERE / "results"
RAW_EVENTS = HERE / "events_raw.txt"
EVENTS_CSV = HERE / "events_taiwan50.csv"
API = "https://api.finmindtrade.com/api/v4/data"
START = "2011-01-01"
BENCH = "0050"

# 非定期審核、或日期有疑慮的事件:列出但不進主結論
SPECIAL = {
    ("2016-12", "2823"): "華亞科下市遞補,非定期審核",
    ("2016-12", "3474"): "華亞科因美光收購下市",
    ("2018-06", "2325"): "矽品因日月光合併下市(2018-04-17 停止交易)",
    ("2018-06", "2327"): "其中一檔被動元件股疑似 2018-04 先遞補矽品,日期不確定",
    ("2018-06", "2492"): "其中一檔被動元件股疑似 2018-04 先遞補矽品,日期不確定",
}

# 測試區間:(名稱, 說明, 起點, 終點)。點位: ("A"|"E", 位移, "close"|"open")
# A=公告日(盤後公布), E=生效前最後交易日(收盤調整)
WINDOWS = [
    ("pre20", "公告前20日", ("A", -20, "close"), ("A", 0, "close")),
    ("pre10", "公告前10日", ("A", -10, "close"), ("A", 0, "close")),
    ("pre5", "公告前5日", ("A", -5, "close"), ("A", 0, "close")),
    ("gap", "公告隔日開盤跳空", ("A", 0, "close"), ("A", 1, "open")),
    ("day1", "公告隔日收盤", ("A", 0, "close"), ("A", 1, "close")),
    ("post_buy", "公告後隔日開盤買到生效", ("A", 1, "open"), ("E", 0, "close")),
    ("hold10", "提前10日抱到生效(主判斷)", ("A", -10, "close"), ("E", 0, "close")),
    ("hold20", "提前20日抱到生效", ("A", -20, "close"), ("E", 0, "close")),
    ("after5", "生效後5日", ("E", 0, "close"), ("E", 5, "close")),
    ("after20", "生效後20日", ("E", 0, "close"), ("E", 20, "close")),
]
MAIN = "hold10"


# ---------------------------------------------------------------- 資料抓取
def _get(params: dict) -> list:
    token = os.getenv("FINMIND_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for attempt in range(8):
        try:
            r = requests.get(API, params=params, headers=headers, timeout=60)
        except requests.RequestException as e:
            print(f"  連線錯誤 {e},10 秒後重試")
            time.sleep(10)
            continue
        if r.status_code == 402 or (r.status_code == 200 and r.json().get("status") == 402):
            print("  FinMind 額度用完(402),等 10 分鐘...")
            time.sleep(600)
            continue
        js = r.json()
        if js.get("status") == 200:
            return js.get("data", [])
        print(f"  FinMind 回應 {js.get('status')}: {js.get('msg')}")
        time.sleep(5)
    raise RuntimeError(f"FinMind 一直失敗: {params}")


def cached(name: str, params: dict) -> pd.DataFrame:
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{name}.json"
    today = dt.date.today().isoformat()
    if f.exists():
        js = json.loads(f.read_text())
        # 價格快取當天有效;除權息/分割/減資快取 7 天有效
        age = (dt.date.today() - dt.date.fromisoformat(js.get("fetched", "2000-01-01"))).days
        if age == 0 or (params.get("dataset") != "TaiwanStockPrice" and age <= 7):
            return pd.DataFrame(js["data"])
    data = _get(params)
    f.write_text(json.dumps({"fetched": today, "data": data}, ensure_ascii=False))
    return pd.DataFrame(data)


def load_splits() -> pd.DataFrame:
    df = cached("splits_all", {"dataset": "TaiwanStockSplitPrice", "start_date": START})
    return df


def load_stock(stock_id: str, splits: pd.DataFrame) -> pd.DataFrame:
    """回傳 index=date,欄位 open/close(原始)、k(當日除權息/分割/減資調整係數)。"""
    p = cached(f"price_{stock_id}", {"dataset": "TaiwanStockPrice", "data_id": stock_id, "start_date": START})
    if p.empty:
        return pd.DataFrame()
    p = p[p["close"] > 0].copy()
    p["date"] = pd.to_datetime(p["date"])
    p = p.set_index("date")[["open", "close"]].astype(float)
    p.loc[p["open"] <= 0, "open"] = p["close"]
    k = pd.Series(1.0, index=p.index)

    adj = []
    d = cached(f"div_{stock_id}", {"dataset": "TaiwanStockDividendResult", "data_id": stock_id, "start_date": START})
    if not d.empty:
        adj += [(r.date, r.before_price, r.after_price) for r in d.itertuples()]
    if not splits.empty:
        s = splits[splits["stock_id"] == stock_id]
        adj += [(r.date, r.before_price, r.after_price) for r in s.itertuples()]
    c = cached(f"capred_{stock_id}", {"dataset": "TaiwanStockCapitalReductionReferencePrice", "data_id": stock_id, "start_date": START})
    if not c.empty:
        adj += [(r.date, r.ClosingPriceonTheLastTradingDay, r.PostReductionReferencePrice) for r in c.itertuples()]
    for date, before, after in adj:
        try:
            before, after = float(before), float(after)
        except (TypeError, ValueError):
            continue
        if before <= 0 or after <= 0:
            continue
        day = pd.Timestamp(date)
        pos = p.index.searchsorted(day)  # 生效當日(或之後第一個交易日)
        if pos < len(p):
            k.iloc[pos] *= after / before
    p["k"] = k
    return p


def adjusted(p: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """對齊 0050 交易日曆,算還原收盤指數 adj_close 與還原開盤 adj_open。"""
    p = p.reindex(calendar.union(p.index)).sort_index()
    p["k"] = p["k"].fillna(1.0)
    p["traded"] = p["close"].notna()
    p["close"] = p["close"].ffill()
    p["open"] = p["open"].fillna(p["close"])
    prev = p["close"].shift(1)
    r = p["close"] / (prev * p["k"]) - 1
    r.iloc[0] = 0.0
    r = r.fillna(0.0)
    p["ret"] = r
    p["adj_close"] = (1 + r).cumprod()
    p["adj_open"] = p["adj_close"] * p["open"] / p["close"]
    p = p.reindex(calendar)
    return p


# ---------------------------------------------------------------- 事件
def third_friday(y: int, m: int, n: int) -> dt.date:
    d = dt.date(y, m, 1)
    d += dt.timedelta(days=(4 - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def last_trading_on_or_before(cal: pd.DatetimeIndex, day: dt.date):
    ts = pd.Timestamp(day)
    if ts > cal[-1]:
        return None  # 還沒到
    pos = cal.searchsorted(ts, side="right") - 1
    return cal[pos] if pos >= 0 else None


def build_events(cal: pd.DatetimeIndex) -> pd.DataFrame:
    rows = []
    for line in RAW_EVENTS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        review, adds, dels = [x.strip() for x in line.split("|")]
        y, m = map(int, review.split("-"))
        a = last_trading_on_or_before(cal, third_friday(y, m, 1))
        e = last_trading_on_or_before(cal, third_friday(y, m, 3))
        for action, group in (("add", adds), ("del", dels)):
            for item in group.split(","):
                sid, name = item.strip().split(" ", 1)
                note = SPECIAL.get((review, sid), "")
                if not note and y < 2017:
                    note = "日期依規則推定"
                rows.append(dict(review=review,
                                 announce_date=a.date().isoformat() if a is not None else "",
                                 effective_last_day=e.date().isoformat() if e is not None else "",
                                 action=action, stock_id=sid, name=name.strip(), note=note))
    ev = pd.DataFrame(rows)
    ev.to_csv(EVENTS_CSV, index=False, encoding="utf-8-sig")
    return ev


# ---------------------------------------------------------------- 計算
def point_value(p: pd.DataFrame, cal: pd.DatetimeIndex, base: pd.Timestamp | None, off: int, kind: str):
    if base is None:
        return None
    pos = cal.get_loc(base) + off
    if pos < 0 or pos >= len(cal):
        return None
    v = p[f"adj_{kind}"].iloc[pos]
    return None if pd.isna(v) else float(v)


def event_returns(ev: pd.DataFrame, series: dict, cal: pd.DatetimeIndex, cost: float) -> pd.DataFrame:
    bench = series[BENCH]
    out = []
    for r in ev.itertuples():
        p = series.get(r.stock_id)
        rec = r._asdict()
        rec.pop("Index")
        A = pd.Timestamp(r.announce_date) if r.announce_date else None
        E = pd.Timestamp(r.effective_last_day) if r.effective_last_day else None
        rec["jump_warn"] = ""
        if p is None or p["close"].isna().all():
            rec["note"] = (rec["note"] + ";無價格").strip(";")
            out.append(rec)
            continue
        if A is not None:
            lo = max(cal.get_loc(A) - 25, 0)
            hi = min((cal.get_loc(E) if E is not None else cal.get_loc(A)) + 25, len(cal) - 1)
            seg = p.iloc[lo:hi + 1]
            lim = 0.105 if A.year >= 2015 else 0.075
            big = seg[(seg["ret"].abs() > lim) & seg["traded"]]
            if len(big):
                rec["jump_warn"] = ",".join(f"{d.date()}:{x:+.0%}" for d, x in big["ret"].items())
        for name, _, (b0, o0, k0), (b1, o1, k1) in WINDOWS:
            base = {"A": A, "E": E}
            s0, s1 = point_value(p, cal, base[b0], o0, k0), point_value(p, cal, base[b1], o1, k1)
            m0, m1 = point_value(bench, cal, base[b0], o0, k0), point_value(bench, cal, base[b1], o1, k1)
            if None in (s0, s1, m0, m1):
                continue
            stock_ret, bench_ret = s1 / s0 - 1, m1 / m0 - 1
            rec[f"{name}_ret"] = stock_ret
            rec[f"{name}_ex"] = stock_ret - bench_ret
        out.append(rec)
    df = pd.DataFrame(out)
    for name, *_ in WINDOWS:
        if f"{name}_ex" not in df:
            df[f"{name}_ex"] = np.nan
            df[f"{name}_ret"] = np.nan
    return df


def stats(x: pd.Series) -> dict:
    x = x.dropna()
    n = len(x)
    if n == 0:
        return dict(n=0, mean=np.nan, median=np.nan, t=np.nan, win=np.nan)
    sd = x.std(ddof=1) if n > 1 else np.nan
    t = x.mean() / (sd / math.sqrt(n)) if n > 1 and sd > 1e-9 else np.nan
    return dict(n=n, mean=x.mean(), median=x.median(), t=t, win=(x > 0).mean())


def summarize(df: pd.DataFrame, cost: float) -> pd.DataFrame:
    rows = []
    for action in ("add", "del"):
        sub = df[df["action"] == action]
        sign = 1 if action == "add" else -1  # 刪除股的交易方向是放空
        for name, label, *_ in WINDOWS:
            gross = sign * sub[f"{name}_ex"]
            for kind, x in (("毛", gross), ("淨", gross - cost)):
                s = stats(x)
                rows.append(dict(action=action, window=name, label=label, kind=kind, **s))
    return pd.DataFrame(rows)


def verdict(x: pd.Series) -> tuple[str, dict]:
    s = stats(x)
    if s["n"] == 0:
        return "資料不足", s
    if s["mean"] > 0 and (s["t"] or 0) >= 2 and s["win"] >= 0.55:
        return "有效", s
    if s["mean"] > 0:
        return "不顯著", s
    return "無效", s


# ---------------------------------------------------------------- 報告
def pct(x, d=2):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:+.{d}f}%"


def rate(x):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:.0f}%"


def num(x, d=2):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}f}"


def table(rows: list[dict], cols: list[tuple[str, str]]) -> str:
    head = "| " + " | ".join(c[1] for c in cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join(str(r.get(c[0], "")) for c in cols) + " |\n" for r in rows)


def write_report(df: pd.DataFrame, cost: float, args) -> str:
    main = df[df["note"].fillna("").str.contains("非定期|下市|不確定") == False]  # noqa: E712
    adds, dels = main[main["action"] == "add"], main[main["action"] == "del"]
    v, s = verdict(adds[f"{MAIN}_ex"] - cost)
    pb_v, pb_s = verdict(adds["post_buy_ex"] - cost)

    # 穩健性:近期(2023 起,0050 規模暴增後)與排除貢獻最大的一次審核
    yr = adds["review"].str[:4].astype(int)
    rv, rs = verdict(adds.loc[yr >= 2023, f"{MAIN}_ex"] - cost)
    contrib = (adds[f"{MAIN}_ex"] - cost).groupby(adds["review"]).sum()
    top_review = contrib.idxmax() if len(contrib) else ""
    xv, xs = verdict(adds.loc[adds["review"] != top_review, f"{MAIN}_ex"] - cost)
    robust = v == "有效" and rv == "有效" and xv == "有效"
    final = "有效(全樣本、近期、排除極端值都通過)" if robust else (
        "效果不佳:近期無效,不建議繼續" if rv == "無效" else "證據不足:只有部分檢查通過")

    L = [f"# 0050 換股事件回測報告\n\n產生時間:{dt.datetime.now():%Y-%m-%d %H:%M}\n"]
    L.append(f"## 總結論:**{final}**\n")
    L.append(f"| 檢查 | 判定 | 扣成本平均超額 | 中位數 | t | 勝率 | n |\n|---|---|---|---|---|---|---|")
    for lab, vv, ss_ in (("全樣本", v, s), ("近期 2023 起", rv, rs), (f"排除 {top_review}(貢獻最大的一次審核)", xv, xs)):
        L.append(f"| {lab} | {vv} | {pct(ss_['mean'])} | {pct(ss_['median'])} | {num(ss_['t'])} | {rate(ss_['win'])} | {ss_['n']} |")
    L.append("")
    L.append(f"## 主判斷:新納入股「提前 10 日抱到生效」(全樣本)→ **{v}**\n")
    L.append(f"- 扣成本後平均超額 {pct(s['mean'])}、中位數 {pct(s['median'])}、t = {num(s['t'])}、勝率 {rate(s['win'])}(n = {s['n']})")
    L.append(f"- 公告後才買(隔日開盤)抱到生效:扣成本後平均超額 {pct(pb_s['mean'])}、t = {num(pb_s['t'])}、勝率 {rate(pb_s['win'])} → {pb_v}")
    L.append(f"- 判斷標準:有效 = 平均 > 0 且 t ≥ 2 且勝率 ≥ 55%;不顯著 = 平均 > 0 但未達標;無效 = 其餘")
    L.append(f"- 這是**完美預測**下的上限,實盤還要扣掉猜錯的成本。而且「會被納入」本身就代表審核前股價漲得多(市值排名靠漲上去),公告前的報酬有後見之明成分,實盤會更差。")
    L.append(f"- 成本:來回 {cost * 100:.3f}%(手續費 0.1425%×2×{args.fee_discount} 折、證交稅 0.3%、滑價每邊 {args.slippage * 100:.2f}%)。刪除股的交易方向視為放空,未計借券費。\n")

    def block(sub: pd.DataFrame, sign: int) -> str:
        rows = []
        for name, label, *_ in WINDOWS:
            g = stats(sign * sub[f"{name}_ex"])
            n_ = stats(sign * sub[f"{name}_ex"] - cost)
            rows.append(dict(label=label, n=g["n"], g=pct(g["mean"]), med=pct(g["median"]),
                             net=pct(n_["mean"]), t=num(n_["t"]), win=rate(n_["win"])))
        return table(rows, [("label", "區間"), ("n", "樣本"), ("g", "毛超額平均"), ("med", "毛超額中位"),
                            ("net", "扣成本平均"), ("t", "t 值"), ("win", "扣成本勝率")])

    L.append("## 新納入股(買進)超額報酬 vs 0050\n")
    L.append(block(adds, 1))
    L.append("\n## 刪除股(放空方向:正數代表放空有賺)\n")
    L.append(block(dels, -1))

    L.append("\n## 分期比較(新納入股、提前 10 日抱到生效、扣成本)\n")
    rows = []
    for lo, hi in ((2011, 2016), (2017, 2022), (2023, 2026)):
        sub = adds[adds["review"].str[:4].astype(int).between(lo, hi)]
        for name in ("pre10", "hold10", "post_buy", "after20"):
            st = stats(sub[f"{name}_ex"] - (0 if name == "pre10" else cost))
            rows.append(dict(p=f"{lo}–{hi}", w=dict((w[0], w[1]) for w in WINDOWS)[name] + ("(毛)" if name == "pre10" else ""),
                             n=st["n"], m=pct(st["mean"]), md=pct(st["median"]), t=num(st["t"]), win=rate(st["win"])))
    L.append(table(rows, [("p", "期間"), ("w", "區間"), ("n", "樣本"), ("m", "平均"), ("md", "中位"), ("t", "t"), ("win", "勝率")]))

    L.append("\n## 逐筆明細(新納入股)\n")
    rows = []
    for r in df[df["action"] == "add"].sort_values("review").itertuples():
        rows.append(dict(rv=r.review, id=r.stock_id, nm=r.name, a=r.announce_date,
                         pre10=pct(r.pre10_ex, 1), gap=pct(r.gap_ex, 1), pb=pct(r.post_buy_ex, 1),
                         h10=pct(r.hold10_ex, 1), a20=pct(r.after20_ex, 1), note=r.note,
                         w=r.jump_warn))
    L.append(table(rows, [("rv", "審核"), ("id", "代號"), ("nm", "名稱"), ("a", "公告日"), ("pre10", "公告前10日"),
                          ("gap", "隔日跳空"), ("pb", "公告後買到生效"), ("h10", "提前10日到生效"),
                          ("a20", "生效後20日"), ("note", "備註"), ("w", "單日大漲跌")]))
    L.append("\n數字皆為「個股報酬 − 同期 0050 報酬」,未扣成本。")
    L.append("\n## 資料說明\n")
    L.append("- 事件來源:維基百科「臺灣50指數」成份股變動表;公告日 = 3/6/9/12 月第一個週五(遇休市取前一交易日),生效 = 第三個週五收盤(同上)。2017 年起已用中央社/鉅亨報導抽查 6 次皆吻合,2017 年前為依規則推定。")
    L.append("- 價格:FinMind TaiwanStockPrice 原始價,以除權息、分割、面額變更、減資的前後參考價自行還原。")
    L.append("- 非定期審核或日期有疑慮的事件(" + "、".join(sorted({f'{k[0]} {k[1]}' for k in SPECIAL})) + ")列在明細但不計入統計。")
    L.append("- 「單日大漲跌」欄有值代表區間內有超過漲跌停幅度的單日變動,可能是未還原的公司行動,該筆結果請保留懷疑。")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- 主程式
def run(args, series_loader=None, cal=None):
    cost = 0.001425 * 2 * args.fee_discount + 0.003 + args.slippage * 2
    if series_loader is None:
        splits = load_splits()
        bench_raw = load_stock(BENCH, splits)
        cal = bench_raw.index
        series_loader = lambda sid: load_stock(sid, splits)  # noqa: E731
    ev = build_events(cal)
    series = {}
    ids = [BENCH] + sorted(set(ev["stock_id"]))
    for i, sid in enumerate(ids, 1):
        print(f"[{i}/{len(ids)}] {sid}")
        raw = series_loader(sid)
        series[sid] = adjusted(raw, cal) if not raw.empty else None
    df = event_returns(ev, series, cal, cost)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "event_returns.csv", index=False, encoding="utf-8-sig")
    main = df[df["note"].fillna("").str.contains("非定期|下市|不確定") == False]  # noqa: E712
    summarize(main, cost).to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
    rep = write_report(df, cost, args)
    (OUT / "report.md").write_text(rep, encoding="utf-8")
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(rep)
    print(rep[:1500])
    return df


def selftest():
    """假資料:納入股從公告前 10 日起每天多漲 0.5%,其餘持平 → hold10 超額應為 1.005^天數 − 1。"""
    import tempfile
    global OUT, EVENTS_CSV
    tmp = Path(tempfile.mkdtemp())
    OUT, EVENTS_CSV = tmp / "results", tmp / "events.csv"  # 不覆蓋真實結果
    cal = pd.bdate_range("2011-01-03", "2026-12-08")

    def fake(sid):
        base = np.full(len(cal), 100.0)
        return pd.DataFrame({"open": base, "close": base, "k": 1.0}, index=cal)

    ev = build_events(cal)
    boost = {}
    for r in ev[ev["action"] == "add"].itertuples():
        if r.announce_date and r.effective_last_day:
            a = cal.get_loc(pd.Timestamp(r.announce_date))
            e = cal.get_loc(pd.Timestamp(r.effective_last_day))
            boost.setdefault(r.stock_id, []).append((a - 10, e))

    def loader(sid):
        p = fake(sid)
        if sid in boost:
            mult = np.ones(len(cal))
            for a, e in boost[sid]:
                mult[a + 1:e + 1] = 1.005
            p["close"] = 100 * np.cumprod(mult)
            p["open"] = p["close"]
        if sid == "2330":  # 測試除權:價格掉一半但 k=0.5,還原後報酬應為 0
            p.loc[cal[3000]:, ["open", "close"]] /= 2
            p.loc[cal[3000], "k"] = 0.5
        return p

    class A:
        fee_discount, slippage = 1.0, 0.001
    df = run(A, series_loader=loader, cal=cal)
    adds = df[(df["action"] == "add") & df["hold10_ex"].notna()]
    exp = adds.apply(lambda r: 1.005 ** (cal.get_loc(pd.Timestamp(r.effective_last_day)) - cal.get_loc(pd.Timestamp(r.announce_date)) + 10) - 1, axis=1)
    assert np.allclose(adds["hold10_ex"], exp), "hold10 計算錯誤"
    assert df.loc[df["action"] == "del", "hold10_ex"].abs().max() < 1e-12, "刪除股應為 0"
    s = adjusted(loader("2330"), cal)
    assert abs(s["adj_close"].iloc[-1] - 1) < 1e-12, "除權還原錯誤"
    print("\nSELFTEST OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--fee-discount", type=float, default=1.0, help="手續費折數,例如 0.6")
    ap.add_argument("--slippage", type=float, default=0.001, help="每邊滑價,預設 0.1%")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    else:
        run(a)
