"""時點正確性：交易日曆、各資料的「可使用日」、評估日。

規則（config.yaml 的 pit 區塊）
- 第 M 月營收：M+1 月 11 日（含）起的第一個交易日。
- 財報：依財報期間結束日的年代區分。
    IFRS（期間結束日 >= 2013-01-01）：Q1 5/16、Q2 8/15、Q3 11/15、Q4 次年 4/1
    舊制（期間結束日 <= 2012-12-31）：Q1 5/1、Q2 9/1、Q3 11/1、Q4 次年 5/1
  皆取「該日（含）起的第一個交易日」。extra_lag_days 用於重編敏感度（整體再延後）。
- 已發行股數：只能用評估日「前一交易日（含）以前」公布的數字。
- 評估日收盤後產生訊號，次一交易日開盤成交。
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

IFRS_START = pd.Timestamp("2013-01-01")


# ------------------------------------------------------------------ 讀資料
def load_panel(panel_dir: Path) -> dict[str, pd.DataFrame]:
    p = Path(panel_dir)
    out = {}
    for name in ("price", "month_revenue", "income", "shares", "per", "inst", "margin", "foreign"):
        f = p / f"{name}.parquet"
        if f.is_file():
            out[name] = pd.read_parquet(f)
    for f in p.glob("*__*.parquet"):
        out[f.stem] = pd.read_parquet(f)
    return out


def trading_calendar(panel: dict, end: str | None = None) -> pd.DatetimeIndex:
    """實際交易日：以加權報酬指數有資料的日期為準（TaiwanStockTradingDate 含未來排定日）。"""
    key = next(k for k in panel if k.startswith("TaiwanStockTotalReturnIndex__TAIEX"))
    d = pd.DatetimeIndex(sorted(pd.to_datetime(panel[key]["date"]).unique()))
    return d[d <= pd.Timestamp(end)] if end else d


def next_trading_day(cal: pd.DatetimeIndex, d) -> pd.Timestamp | pd.NaT:
    """d（含）起的第一個交易日。"""
    i = cal.searchsorted(pd.Timestamp(d), side="left")
    return cal[i] if i < len(cal) else pd.NaT


def next_trading_days(cal: pd.DatetimeIndex, ds) -> pd.DatetimeIndex:
    ds = pd.DatetimeIndex(ds)
    i = cal.searchsorted(ds, side="left")
    out = np.full(len(ds), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    ok = i < len(cal)
    out[ok] = cal.values[i[ok]]
    return pd.DatetimeIndex(out)


# ------------------------------------------------------------------ 可使用日
def revenue_available(year: pd.Series, month: pd.Series, cal: pd.DatetimeIndex, day: int = 11) -> pd.DatetimeIndex:
    y = year.astype(int) + (month.astype(int) == 12)
    m = month.astype(int) % 12 + 1
    raw = pd.to_datetime(pd.DataFrame({"year": y, "month": m, "day": day}))
    return next_trading_days(cal, raw)


def _rule_date(period_end: pd.Timestamp, rule: str) -> pd.Timestamp:
    """rule 例：'05-16'（同年）或 '+1y-04-01'（次年）。"""
    y = period_end.year
    if rule.startswith("+1y-"):
        y, rule = y + 1, rule[4:]
    m, d = map(int, rule.split("-"))
    return pd.Timestamp(year=y, month=m, day=d)


def report_available(period_end: pd.Series, cal: pd.DatetimeIndex, pit_cfg: dict, extra_lag_days: int = 0) -> pd.DatetimeIndex:
    pe = pd.to_datetime(period_end)
    rules = pit_cfg["financial_report"]
    raw = []
    for x in pe:
        era = rules["ifrs"] if x >= IFRS_START else rules["pre_ifrs"]
        q = f"Q{(x.month - 1) // 3 + 1}"
        raw.append(_rule_date(x, era[q]) + timedelta(days=extra_lag_days))
    return next_trading_days(cal, raw)


# ------------------------------------------------------------------ 評估日
def evaluation_dates(cal: pd.DatetimeIndex, start: str, end: str, pit_cfg: dict) -> pd.DataFrame:
    """每月營收可使用日＋財報更新日（依年代）。回傳 date、kind（revenue／report）。"""
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    rows = []
    for y in range(s.year, e.year + 1):
        for m in range(1, 13):
            rows.append((next_trading_day(cal, date(y, m, pit_cfg["month_revenue_day"])), "revenue"))
        # 財報更新日：用「上一季期末」推回規則（同一套 report_available）
        for qend in (f"{y}-03-31", f"{y}-06-30", f"{y}-09-30", f"{y - 1}-12-31"):
            d = report_available(pd.Series([qend]), cal, pit_cfg)[0]
            rows.append((d, "report"))
    df = pd.DataFrame(rows, columns=["date", "kind"]).dropna()
    df = df[(df["date"] >= s) & (df["date"] <= e)]
    df = df.groupby("date", as_index=False)["kind"].agg(lambda k: "+".join(sorted(set(k))))
    return df.sort_values("date").reset_index(drop=True)
