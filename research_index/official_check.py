"""以證交所官方月表抽樣核對 FinMind 序列（加權指數 OHLC、0050、00631L 收盤）。每次請求間隔 3 秒。"""
import json
import time
import urllib.request

import pandas as pd

IDX = "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={ym}01&response=json"
STK = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={ym}01&stockNo={code}&response=json"


def _roc(d: str) -> str:
    y, m, dd = d.strip().split("/")
    return f"{int(y) + 1911}-{m}-{dd}"


def _num(x: str) -> float:
    return float(str(x).replace(",", ""))


def _get(url):
    body = json.loads(urllib.request.urlopen(url, timeout=60).read())
    time.sleep(3)
    return body.get("data", []) or []


def check_index(df: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    rows = []
    s = df.set_index("date")
    for ym in months:
        for r in _get(IDX.format(ym=ym)):
            d = _roc(r[0])
            if d not in s.index:
                rows.append({"date": d, "issue": "missing_in_finmind"}); continue
            for k, v in zip(("taiex_open", "taiex_high", "taiex_low", "taiex_close"), r[1:5]):
                rows.append({"date": d, "field": k, "official": _num(v), "finmind": s.at[d, k],
                             "match": abs(_num(v) - s.at[d, k]) < 0.015})
    return pd.DataFrame(rows)


def check_stock(df: pd.DataFrame, col: str, code: str, months: list[str]) -> pd.DataFrame:
    rows = []
    s = df.set_index("date")[col]
    for ym in months:
        for r in _get(STK.format(ym=ym, code=code)):
            d, close = _roc(r[0]), r[6]
            if close in ("--", ""):
                continue
            rows.append({"date": d, "official": _num(close), "finmind": s.get(d),
                         "match": d in s.index and abs(_num(close) - s.get(d)) < 0.006})
    return pd.DataFrame(rows)
