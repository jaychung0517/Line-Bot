"""主線 V2：爆量紅 K 事件表（規格 docs/superpowers/specs/2026-12-02-mainline-backtest-design.md §4.1）。

事件沿用 research_v2.qa_rules.events 的爆量與觀察窗乾淨判定，另外補：
  三個倍率（對 T−1 量、T−5..T−1 均量、T−60..T−1 均量，分母不含 T）
  first_in_20d：同股前 20 列內沒有其他流動性爆量紅 K 事件（非流動性事件一律 False）
  warm252：T 之前至少 252 根有效（無旗標）日 K
  censored：該股在 T+40 沒有資料
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.qa_rules import FLAGS, events as qa_events, flag_rows

POST = 40
WARM = 252
DEDUP = 20


def prepare_panel(df: pd.DataFrame, calendar: list[str] | None, actions: pd.DataFrame | None = None) -> pd.DataFrame:
    """加上 V2 列旗標與 any_flag，依 (code, date) 排序；保留 factor／money 欄。"""
    out = flag_rows(df.copy(), calendar, actions)
    if "factor" not in out.columns:
        out["factor"] = 1.0
    out["any_flag"] = out[FLAGS].any(axis=1)
    return out.reset_index(drop=True)


def load_panel(data_dir: Path, factors: Path) -> tuple[pd.DataFrame, list[str]]:
    """讀 V2 artifact：普通股日 K + 官方還原係數 + 旗標；回傳 (panel, 交易日曆)。"""
    px = pd.read_parquet(data_dir / "stock_daily.parquet",
                         columns=["code", "date", "open", "high", "low", "close", "volume", "money"])
    px = px[px["code"].str.fullmatch(r"[1-9]\d{3}") & ~px["code"].str.startswith("91")]
    px = px.drop_duplicates(["code", "date"]).sort_values(["code", "date"]).reset_index(drop=True)
    f = pd.read_parquet(factors)
    px = px.merge(f, on=["code", "date"], how="left")
    px["factor"] = px["factor"].fillna(1.0)
    taiex = load_taiex(data_dir)
    calendar = taiex.loc[taiex["date"] >= "2016-01-01", "date"].tolist()
    return prepare_panel(px, calendar, f), calendar


def load_taiex(data_dir: Path) -> pd.DataFrame:
    raw = json.loads((data_dir / "supplementary" / "finmind_TaiwanStockPrice_TAIEX.json").read_text())
    rows = raw["data"] if isinstance(raw, dict) else raw
    t = pd.DataFrame(rows)[["date", "close"]]
    return t[t["close"] > 0].drop_duplicates("date").sort_values("date").reset_index(drop=True)


def build_events(panel: pd.DataFrame, calendar: list[str] | None) -> pd.DataFrame:
    """回傳全部爆量紅 K 事件（含非流動性、非乾淨，由呼叫端篩選）。"""
    ev = qa_events(panel)
    rows = ev.index.to_numpy()
    g = panel.groupby("code", sort=False)
    v = panel["volume"].astype(float).where(panel["volume"] > 0, 0.0)
    prev1 = g["volume"].shift(1).astype(float)
    avg5 = v.groupby(panel["code"]).transform(lambda s: s.shift(1).rolling(5).mean())
    avg60 = v.groupby(panel["code"]).transform(lambda s: s.shift(1).rolling(60).mean())
    ev = ev.reset_index(drop=True)
    ev.insert(2, "row", rows)
    vv = v.to_numpy()[rows]
    for name, den in (("r_prev1", prev1), ("r_avg5", avg5), ("r_avg60", avg60)):
        d = den.to_numpy()[rows]
        ev[name] = np.where(d > 0, vv / np.where(d > 0, d, 1), np.nan)
    ev["ratio_max"] = ev[["r_prev1", "r_avg5", "r_avg60"]].max(axis=1)
    ev["ratio_bucket"] = pd.cut(ev["ratio_max"], [2, 3, 5, np.inf], right=False,
                                labels=["2-3", "3-5", "5+"]).astype(str)
    pos = g.cumcount().to_numpy()
    size = g["code"].transform("size").to_numpy()
    valid_before = (~panel["any_flag"]).astype(int).groupby(panel["code"]).cumsum() - (~panel["any_flag"]).astype(int)
    ev["warm252"] = valid_before.to_numpy()[rows] >= WARM  # T 之前至少 252 根「有效」日 K
    ev["censored"] = pos[rows] + POST >= size[rows]
    # 只以流動性事件（與正式掃描器門檻一致的母體）判定 20 日內是否重複
    liq = ev[ev["liquid"]]
    prev_row = liq.groupby("code", sort=False)["row"].shift(1)
    ev["first_in_20d"] = False
    ev.loc[liq.index, "first_in_20d"] = (prev_row.isna() | ((liq["row"] - prev_row) > DEDUP)).to_numpy()
    return ev


# 產業分類 -------------------------------------------------------------------
_EXCLUDE = {"ETF", "上櫃指數股票型基金(ETF)", "上櫃ETF", "所有證券", "創新板股票", "創新版股票", "存託憑證",
            "Index", "ETN", "指數投資證券(ETN)", "受益證券", "大盤"}
_RENAME = {"其他電子類": "其他電子業", "數位雲端類": "數位雲端", "居家生活類": "居家生活", "綠能環保類": "綠能環保",
           "運動休閒類": "運動休閒", "電子通路類": "電子通路業", "農業科技業": "農業科技", "觀光事業": "觀光餐旅",
           "金融業": "金融保險"}
_PARENT = {"電子工業"}


def load_industry(info_json: Path) -> pd.DataFrame:
    """每股一列：code, industry, market。多列時：正規化名稱、去掉非股票類別、
    有細分類時去掉母類「電子工業」、取最新日期；同日多個時優先非「其他」。"""
    raw = json.loads(Path(info_json).read_text())
    d = pd.DataFrame(raw["data"] if isinstance(raw, dict) else raw)
    d = d[d["stock_id"].str.fullmatch(r"[1-9]\d{3}")].copy()
    d["industry"] = d["industry_category"].replace(_RENAME)
    d = d[~d["industry"].isin(_EXCLUDE)]
    has_child = d.groupby("stock_id")["industry"].transform(lambda s: (~s.isin(_PARENT)).any())
    d = d[~(d["industry"].isin(_PARENT) & has_child)]
    d["is_other"] = d["industry"].eq("其他")
    d["listed"] = d["type"].isin(["twse", "tpex"])
    d = d.sort_values(["stock_id", "listed", "date", "is_other"], ascending=[True, False, False, True])
    mk = d[d["listed"]].groupby("stock_id")["type"].first()
    out = d.groupby("stock_id", as_index=False).first()[["stock_id", "industry"]]
    out["market"] = out["stock_id"].map(mk).fillna("unknown")
    return out.rename(columns={"stock_id": "code"})
