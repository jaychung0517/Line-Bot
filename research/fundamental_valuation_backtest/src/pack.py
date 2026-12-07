"""把逐檔原始 parquet 合併成分析用的精簡面板（只留需要的欄位），供本地開發與回測使用。

輸出（data/panel/）
  price.parquet        date, stock_id, open, high, low, close, volume, money
  month_revenue.parquet date, stock_id, revenue_year, revenue_month, revenue
  income.parquet       date, stock_id, type, value, origin_name   （綜合損益表全部科目，長表）
  shares.parquet       date, stock_id, shares_issued（只保留股數有變動的日子；之間沿用前值）
  per.parquet          （僅抽樣核對用）
  inst.parquet         外資買賣超（階段 2 抓完才有）
  其他：info / delisting / trading_date / par_value / split / benchmark_* 直接複製
  official/            官方除權息、減資、公司基本資料原始檔
  manifest.csv         原始檔 SHA-256；panel_manifest.csv 面板檔 SHA-256
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pandas as pd

from .fetch import data_dir

KEEP = {
    "TaiwanStockPrice": ("price", {"Trading_Volume": "volume", "Trading_money": "money", "max": "high", "min": "low"},
                         ["date", "stock_id", "open", "high", "low", "close", "volume", "money"]),
    "TaiwanStockMonthRevenue": ("month_revenue", {}, ["date", "stock_id", "revenue_year", "revenue_month", "revenue"]),
    "TaiwanStockFinancialStatements": ("income", {}, ["date", "stock_id", "type", "value", "origin_name"]),
    "TaiwanStockShareholding": ("shares", {"NumberOfSharesIssued": "shares_issued"},
                                ["date", "stock_id", "shares_issued"]),
    "TaiwanStockPER": ("per", {}, None),
    "TaiwanStockInstitutionalInvestorsBuySell": ("inst", {}, None),
}
COPY = ["TaiwanStockInfo", "TaiwanStockDelisting", "TaiwanStockTradingDate", "TaiwanStockParValueChange",
        "TaiwanStockSplitPrice", "TaiwanStockTotalReturnIndex", "TaiwanStockDividendResult", "TaiwanStockDividend"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def pack(base: Path | None = None, out: Path | None = None) -> pd.DataFrame:
    base = base or data_dir()
    out = out or base / "panel"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for ds, (name, ren, cols) in KEEP.items():
        files = sorted((base / "raw" / "finmind" / ds).glob("*.parquet"))
        if not files:
            continue
        df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True).rename(columns=ren)
        if cols:
            df = df[cols]
        if name == "shares":
            df = df.sort_values(["stock_id", "date"])
            df = df[df.groupby("stock_id")["shares_issued"].diff().ne(0)]
        df.to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
        rows.append((f"{name}.parquet", ds, len(files), len(df)))
    for ds in COPY:
        for f in sorted((base / "raw" / "finmind" / ds).glob("*.parquet")):
            dst = out / f"{ds}__{f.name}"
            shutil.copy2(f, dst)
            rows.append((dst.name, ds, 1, len(pd.read_parquet(f))))
    off = base / "raw" / "official"
    if off.is_dir():
        shutil.copytree(off, out / "official", dirs_exist_ok=True)
    if (base / "manifest.csv").is_file():
        shutil.copy2(base / "manifest.csv", out / "manifest.csv")
    pm = pd.DataFrame(rows, columns=["file", "dataset", "source_files", "rows"])
    pm["sha256"] = [sha(out / f) for f in pm["file"]]
    pm.to_csv(out / "panel_manifest.csv", index=False)
    print(pm.to_string(index=False))
    return pm


if __name__ == "__main__":
    pack()
