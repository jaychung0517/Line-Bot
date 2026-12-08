"""結算日雙買研究:資料抓取與快取。

來源
- 期交所「選擇權最後結算價」:到期日清單與官方結算價(週三、週五、月選)
- FinMind TaiwanOptionDaily:到期日當天的選擇權行情(含前一晚夜盤收盤)
- FinMind TaiwanFuturesDaily:台指期日盤、夜盤收盤
- FinMind TaiwanStockPrice(TAIEX):加權指數日線
- FinMind USStockPrice:那斯達克(^IXIC)、費半 ETF(SOXX)、VIX
- 證交所 MI_5MINS_INDEX:到期日每 5 秒加權指數(取 09:15 進場點)

環境變數 FINMIND_TOKEN 可有可無。快取在 research_straddle/cache/。
"""
from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
CACHE.mkdir(exist_ok=True)
FINMIND = "https://api.finmindtrade.com/api/v4/data"
UA = {"User-Agent": "Mozilla/5.0"}


def _cache(name: str):
    return CACHE / name


def finmind(params: dict, name: str, refresh: bool = False) -> pd.DataFrame:
    f = _cache(f"{name}.pkl")
    if f.exists() and not refresh:
        return pd.read_pickle(f)
    token = os.getenv("FINMIND_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for _ in range(8):
        try:
            r = requests.get(FINMIND, params=params, headers=headers, timeout=120)
            js = r.json()
        except Exception as e:  # noqa: BLE001
            print(f"  FinMind 連線錯誤 {e},15 秒後重試")
            time.sleep(15)
            continue
        if js.get("status") == 402 or r.status_code == 402:
            print("  FinMind 額度用完,等 10 分鐘...")
            time.sleep(600)
            continue
        if js.get("status") == 200:
            df = pd.DataFrame(js.get("data", []))
            df.to_pickle(f)
            return df
        print(f"  FinMind {js.get('status')}: {js.get('msg')}")
        time.sleep(10)
    raise RuntimeError(f"FinMind 失敗 {params}")


# ---------------------------------------------------------------- 到期日
def expiries(start_year: int = 2017, end_year: int = 2026, refresh_last: bool = True) -> pd.DataFrame:
    """回傳 date, contract, fsp(官方最後結算價), kind(month/wed/fri)。"""
    frames = []
    last = pd.Timestamp.today()
    for y in range(start_year, end_year + 1):
        for q in range(4):
            m0, m1 = 3 * q + 1, 3 * q + 3
            f = _cache(f"fsp_{y}Q{q + 1}.csv")
            current = y == last.year and m0 <= last.month <= m1
            if f.exists() and not (refresh_last and current):
                frames.append(pd.read_csv(f, dtype=str))
                continue
            if pd.Timestamp(y, m0, 1) > last:
                continue
            data = {"commodityIds": "2", "start_year": str(y), "start_month": f"{m0:02d}",
                    "end_year": str(y), "end_month": f"{m1:02d}", "button": "送出查詢"}
            t = None
            for i in range(4):
                r = requests.post("https://www.taifex.com.tw/cht/5/optIndxFSP", data=data, headers=UA, timeout=60)
                r.encoding = "utf-8"
                try:
                    t = next(x for x in pd.read_html(io.StringIO(r.text)) if len(x.columns) == 3)
                    break
                except (StopIteration, ValueError):
                    print(f"  期交所 {y}Q{q + 1} 沒拿到表格,重試")
                    time.sleep(10 * (i + 1))
            if t is None:
                raise RuntimeError(f"期交所最後結算價 {y}Q{q + 1} 抓不到")
            t.columns = ["date", "contract", "fsp"]
            t = t.astype(str)
            t.to_csv(f, index=False)
            frames.append(t)
            time.sleep(2)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    df["fsp"] = pd.to_numeric(df["fsp"], errors="coerce")
    df["contract"] = df["contract"].str.strip()
    df["kind"] = df["contract"].map(lambda c: "fri" if "F" in c else ("wed" if "W" in c else "month"))
    return df.dropna(subset=["fsp"]).drop_duplicates(["date", "contract"]).sort_values("date").reset_index(drop=True)


# ---------------------------------------------------------------- 選擇權日資料
def option_day(date: pd.Timestamp) -> pd.DataFrame:
    d = date.strftime("%Y-%m-%d")
    return finmind({"dataset": "TaiwanOptionDaily", "data_id": "TXO", "start_date": d, "end_date": d},
                   f"txo_{date:%Y%m%d}")


# ---------------------------------------------------------------- 指數與期貨
def taiex_daily(start="2017-01-01") -> pd.DataFrame:
    df = finmind({"dataset": "TaiwanStockPrice", "data_id": "TAIEX", "start_date": start}, "taiex_daily",
                 refresh=True)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")[["open", "max", "min", "close"]].astype(float)


def tx_futures(start_year=2017, end_year=2026) -> pd.DataFrame:
    frames = []
    for y in range(start_year, end_year + 1):
        df = finmind({"dataset": "TaiwanFuturesDaily", "data_id": "TX",
                      "start_date": f"{y}-01-01", "end_date": f"{y}-12-31"}, f"tx_{y}", refresh=(y == end_year))
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    return df


def us_daily(symbol: str, start="2016-12-01") -> pd.Series:
    df = finmind({"dataset": "USStockPrice", "data_id": symbol, "start_date": start},
                 f"us_{symbol.strip('^')}", refresh=True)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")["Close"].astype(float)


def index_5s(date: pd.Timestamp) -> pd.Series:
    """證交所每 5 秒加權指數(index=HH:MM:SS 字串)。"""
    f = _cache(f"idx5s_{date:%Y%m%d}.csv")
    if f.exists():
        s = pd.read_csv(f, dtype={"t": str}).set_index("t")["v"]
        return s
    d = date.strftime("%Y-%m-%d")
    try:  # FinMind 比證交所快很多;拿不到再用證交所
        fm = finmind({"dataset": "TaiwanVariousIndicators5Seconds", "start_date": d, "end_date": d},
                     f"fm5s_{date:%Y%m%d}")
        if len(fm) and "TAIEX" in fm:
            s = pd.Series(fm["TAIEX"].astype(float).values, index=fm["date"].str[11:19], name="v")
            s.index.name = "t"
            s.to_frame().to_csv(f)
            _cache(f"fm5s_{date:%Y%m%d}.pkl").unlink(missing_ok=True)
            return s
    except Exception as e:  # noqa: BLE001
        print(f"  FinMind 5 秒指數失敗 {d}: {e}")
    url = f"https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_INDEX?date={date:%Y%m%d}&response=json"
    for i in range(6):
        try:
            js = requests.get(url, headers=UA, timeout=30).json()
            if js.get("stat") == "OK":
                s = pd.Series({r[0]: float(r[1].replace(",", "")) for r in js["data"]}, name="v")
                s.index.name = "t"
                s.to_frame().to_csv(f)
                time.sleep(2)
                return s
            print(f"  證交所 {date:%Y-%m-%d}: {js.get('stat')}")
            return pd.Series(dtype=float)
        except Exception:  # noqa: BLE001
            time.sleep(10 * (i + 1))
    return pd.Series(dtype=float)
