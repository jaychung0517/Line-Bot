"""股票池：上市＋上櫃普通股（含之後下市者），排除金融保險、ETF、TDR、特別股、興櫃期間。

上市櫃起始日（board_start）
- 現存公司：官方公司基本資料的上市日期（TWSE OpenAPI t187ap03_L）或上櫃日期（TPEx t187ap03_O）。
  上櫃轉上市者，官方只給上市日；若上市日之前該代號已出現在櫃買中心除權息結果表（官方證據），
  起始日改為最早一筆櫃買除權息日（保守：實際上櫃日可能更早）；FinMind 下市櫃名單在上市日前後 30 天內有紀錄者，用第一筆股價日。
- 下市公司：沒有官方上市日，用 FinMind 第一筆股價日（可能含興櫃期間，品質報告量化）。
- 起始日之前的股價（興櫃）不進股票池、不算上市櫃年數，本益比歷史也從起始日起算（features.compute_features 的 board_start）。

每個評估日的條件（config universe）
- 上市櫃滿 min_listed_years 年；近 20 日平均成交金額 >= min_avg_turnover_20d；收盤價 >= min_price；當日有成交。
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

FIN_PAT = re.compile("金融|保險|證券")


def is_ordinary_code(code: str) -> bool:
    return bool(re.fullmatch(r"[1-9]\d{3}", str(code))) and not str(code).startswith("91")


def _ymd(s) -> pd.Timestamp | pd.NaT:
    s = re.sub(r"\D", "", str(s))
    if len(s) == 8:
        return pd.Timestamp(f"{s[:4]}-{s[4:6]}-{s[6:]}")
    if len(s) == 7:      # 民國年
        return pd.Timestamp(f"{int(s[:3]) + 1911}-{s[3:5]}-{s[5:]}")
    return pd.NaT


def official_listing_dates(official_dir: Path | None) -> pd.DataFrame:
    rows = []
    if official_dir is None:
        return pd.DataFrame(columns=["stock_id", "market", "listed", "industry_code"])
    p = Path(official_dir)
    f = p / "twse_company_basic.json"
    if f.is_file():
        for r in json.loads(f.read_bytes()):
            rows.append((r["公司代號"].strip(), "twse", _ymd(r.get("上市日期", "")), str(r.get("產業別", "")).strip()))
    f = p / "tpex_company_basic.csv"
    if f.is_file():
        b = f.read_bytes()
        for enc in ("utf-8-sig", "big5", "cp950"):
            try:
                d = pd.read_csv(io.BytesIO(b), dtype=str, encoding=enc)
                break
            except (UnicodeDecodeError, pd.errors.ParserError):
                d = None
        if d is not None:
            for _, r in d.iterrows():
                rows.append((str(r["公司代號"]).strip(), "tpex", _ymd(r.get("上櫃日期", "")), str(r.get("產業別", "")).strip()))
    return pd.DataFrame(rows, columns=["stock_id", "market", "listed", "industry_code"])


def stock_master(panel: dict, official_dir: Path | None) -> pd.DataFrame:
    """每檔：board_start、last_date、是否下市、是否金融、board_start 來源。"""
    px = panel["price"]
    first_last = px[px["close"] > 0].groupby("stock_id")["date"].agg(["min", "max"])
    first_last = first_last.rename(columns={"min": "first_price", "max": "last_price"})
    first_last.index = first_last.index.astype(str)
    m = first_last.reset_index()
    m["first_price"] = pd.to_datetime(m["first_price"])
    m["last_price"] = pd.to_datetime(m["last_price"])
    m = m[m["stock_id"].map(is_ordinary_code)]
    info_key = next(k for k in panel if k.startswith("TaiwanStockInfo"))
    dl_key = next(k for k in panel if k.startswith("TaiwanStockDelisting"))
    info, dl = panel[info_key], panel[dl_key].copy()
    dl["date"] = pd.to_datetime(dl["date"])
    fin = set(info.loc[info["industry_category"].astype(str).str.contains(FIN_PAT), "stock_id"])
    off = official_listing_dates(official_dir)
    fin |= set(off.loc[off["industry_code"] == "17", "stock_id"])
    m["financial"] = m["stock_id"].isin(fin)
    o = off.dropna(subset=["listed"]).sort_values("listed").drop_duplicates("stock_id")
    m = m.merge(o[["stock_id", "market", "listed"]], on="stock_id", how="left")
    # 上櫃轉上市：下市櫃名單在上市日 ±30 天內有紀錄
    dlg = dl.groupby("stock_id")["date"].apply(list).to_dict()

    def transferred(r):
        if r["market"] != "twse" or pd.isna(r["listed"]):
            return False
        return any(abs((d - r["listed"]).days) <= 30 for d in dlg.get(r["stock_id"], []))

    m["transfer_from_tpex"] = m.apply(transferred, axis=1)
    # 上櫃轉上市（官方證據）：TWSE 上市日之前，該代號已出現在櫃買中心除權息結果表 → 以最早一筆櫃買除權息日為起始（保守）
    tpex_first = pd.Series(dtype="datetime64[ns]")
    if official_dir is not None:
        from .corporate import official_events
        ev = official_events(Path(official_dir))
        if len(ev):
            ev = ev[ev["market"] == "tpex"].assign(date=lambda x: pd.to_datetime(x["date"]))
            tpex_first = ev.groupby("stock_id")["date"].min()
    m["tpex_first_exright"] = m["stock_id"].map(tpex_first)
    m["tpex_before_twse"] = (m["market"] == "twse") & m["tpex_first_exright"].notna() & \
        (m["tpex_first_exright"] < m["listed"])
    src = np.where(m["listed"].isna(), "first_price",
                   np.where(m["transfer_from_tpex"], "first_price(上櫃轉上市)",
                            np.where(m["tpex_before_twse"], "tpex_exright(上櫃轉上市)", "official")))
    m["board_start_source"] = src
    m["board_start"] = np.where(src == "official", m["listed"],
                                np.where(m["tpex_before_twse"] & ~m["transfer_from_tpex"], m["tpex_first_exright"],
                                         m["first_price"]))
    m["board_start"] = pd.to_datetime(m["board_start"])
    # 官方上市日早於 FinMind 第一筆股價（2005 以前上市）→ 以官方為準不影響；取兩者較晚者作為「有股價且已上市櫃」
    m["board_start"] = m[["board_start", "first_price"]].max(axis=1)
    last_dl = dl.sort_values("date").groupby("stock_id")["date"].last()
    m["delist_date"] = m["stock_id"].map(last_dl)
    # 是否已下市：股價在資料終點前 20 天以上就停止（TaiwanStockInfo 含歷史列，不能用來判斷現存）
    m["delisted"] = m["last_price"] < m["last_price"].max() - pd.Timedelta(days=20)
    return m.reset_index(drop=True)


def eligible_mask(md, master: pd.DataFrame, ucfg: dict) -> np.ndarray:
    """回傳 (日期 × 股票) 布林矩陣：當日是否在股票池。md 為 engine.MarketData。"""
    ms = master.set_index("stock_id").reindex(md.stocks)
    start = ms["board_start"].values.astype("datetime64[ns]")
    yrs = np.timedelta64(int(365.25 * ucfg["min_listed_years"]), "D")
    listed_ok = md.dates.values[:, None] >= (start + yrs)[None, :]
    listed_ok &= ~np.isnat(start)[None, :]
    not_fin = ~(ms["financial"].fillna(False).values.astype(bool)) if ucfg.get("exclude_financials", True) \
        else np.ones(len(md.stocks), bool)
    liq = md.money_ma20 >= ucfg["min_avg_turnover_20d"]
    px_ok = md.close >= ucfg["min_price"]
    traded = md.volume > 0
    return listed_ok & not_fin[None, :] & liq & px_ok & traded
