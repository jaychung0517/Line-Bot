"""影子追蹤的外部訊號：主選股程式的盤後快照、使用者的觀察清單（規格 2026-12-03-notify-design §5、§6）。

追蹤方式（所有外部來源相同）：訊號日隔天開盤進場；記錄持有 5／10／20 個交易日的報酬，
以及「停損 −10%／停利 +20%／最長 40 日」的結果；同期等權全市場作比較。
"""
import datetime
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.exits import COST_CONS, COST_MAIN, _path, net_pct
from research_v2.mainline.features import pit_adjusted
from research_v2.qa_rules import tick_of

SECTION_TXT = {"low_surge": "低檔爆量", "spring": "彈簧", "fvg": "FVG", "breakout": "突破", "crt_single": "CRT單根",
               "crt_five": "CRT五根", "momentum": "動能突破"}
WATCH = "我的觀察"
WATCH_COLS = ["日期", "代碼", "型態／理由", "備註"]
HORIZONS = (5, 10, 20)
EXT_COLS = ["source", "code", "date", "name", "note"]
POS_COLS = ["source", "code", "date", "name", "note", "status", "entry_date", "entry_price", "days",
            "ret5", "ret10", "ret20", "bench20", "r40_status", "r40_exit_date", "r40_reason", "r40_ret_main",
            "r40_ret_cons", "bench40"]


def snapshot_signals(folder) -> pd.DataFrame:
    rows = []
    for p in sorted(Path(folder).glob("????-??-??.json")):
        try:
            snap = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"快照讀取失敗 {p.name}：{e}")
            continue
        if snap.get("status") != "confirmed":
            continue
        for r in snap.get("records", []):
            sec = r.get("section") or r.get("strategy") or "其他"
            rows.append({"source": f"主程式｜{SECTION_TXT.get(sec, sec)}", "code": str(r.get("stock_code", "")).strip(),
                         "date": snap.get("date"), "name": r.get("stock_name", ""), "note": ""})
    return pd.DataFrame(rows, columns=EXT_COLS)


def parse_date(x, today: str) -> str | None:
    s = str(x or "").strip().replace(".", "/").replace("-", "/")
    if not s:
        return None
    s = s.split(" ")[0]                               # 「2026/12/4 0:00:00」只取日期
    us = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)   # 試算表英文地區設定 M/D/YYYY
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s) or re.fullmatch(r"(\d{1,2})/(\d{1,2})", s)
    try:
        if us:
            d = datetime.date(int(us[3]), int(us[1]), int(us[2]))
        elif m and len(m.groups()) == 3:
            d = datetime.date(int(m[1]), int(m[2]), int(m[3]))
        elif m:
            y = int(today[:4])
            d = datetime.date(y, int(m[1]), int(m[2]))
            t = datetime.date.fromisoformat(today)
            if (d - t).days > 180:                    # 年初填去年年底的日期（例如 1/3 填 12/31）
                d = datetime.date(y - 1, int(m[1]), int(m[2]))
        else:
            return None
    except ValueError:
        return None
    return d.isoformat() if d.isoformat() <= today else None


def parse_code(x) -> str:
    """「2330」「2330 台積電」「00631L」「50」（試算表把 0050 當數字）→ 股票代碼；認不出來回傳空字串。"""
    s = str(x or "").strip().upper()
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    m = re.match(r"(\d{1,6}[A-Z]?)(?:\.TWO?)?(?:\b|\s|$)", s)
    if not m:
        return ""
    c = m[1]
    return c.zfill(4) if c.isdigit() and len(c) < 4 else c


def watchlist_signals(csv_path, today: str, names: dict | None = None) -> pd.DataFrame:
    p = Path(csv_path)
    if not p.exists():
        return pd.DataFrame(columns=EXT_COLS)
    w = pd.read_csv(p, dtype=str).fillna("")
    rows = []
    for _, r in w.iterrows():
        code = parse_code(r.get("代碼", ""))
        d = parse_date(r.get("日期", ""), today)
        if not code or not d:
            continue
        note = " ".join(x for x in (str(r.get("型態／理由", "")).strip(), str(r.get("備註", "")).strip()) if x)
        rows.append({"source": WATCH, "code": code, "date": d, "name": (names or {}).get(code, ""), "note": note})
    return pd.DataFrame(rows, columns=EXT_COLS)


def merge_signals(old: pd.DataFrame, new: list[pd.DataFrame]) -> pd.DataFrame:
    """累積保存（快照只留 30 天、觀察清單可能被刪改）；同來源＋代碼＋日期以第一次讀到的為準。"""
    parts = [x for x in [old, *new] if x is not None and len(x)]
    if not parts:
        return pd.DataFrame(columns=EXT_COLS)
    s = pd.concat(parts, ignore_index=True)[EXT_COLS]
    s["code"] = s["code"].astype(str)
    return s.drop_duplicates(["source", "code", "date"], keep="first").sort_values(["date", "source", "code"]).reset_index(drop=True)


def _ret(entry, px, tick):
    return net_pct(entry, [(1.0, px)], COST_CONS, tick)


def track_external(signals: pd.DataFrame, panel: pd.DataFrame, ew: pd.DataFrame | None) -> pd.DataFrame:
    ewc = ew.set_index("date")["close"] if ew is not None else None
    out, cache = [], {}
    for _, s in signals.iterrows():
        row = {k: s.get(k) for k in EXT_COLS}
        row.update({k: None for k in POS_COLS if k not in row})
        code = str(s["code"])
        if code not in cache:
            sub = panel[panel["code"] == code].reset_index(drop=True)
            cache[code] = pit_adjusted(sub.assign(**{k: False for k in ("F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC",
                                                                         "F_OFF_TICK", "F_EMERGING", "F_LIMIT")})) if len(sub) else sub
        a = cache[code]
        if not len(a):
            row["status"] = "NO_DATA"; out.append(row); continue
        dates = a["date"].to_numpy()
        i = int(np.searchsorted(dates, s["date"], side="right") - 1)   # 非交易日 → 前一個交易日
        if i < 0:
            row["status"] = "NO_DATA"; out.append(row); continue
        if i + 1 >= len(a):
            row["status"] = "PENDING"; out.append(row); continue
        O, H, L, C = (a["a_" + k].to_numpy(float) for k in ("open", "high", "low", "close"))
        px = O[i + 1]
        scale = C[i] / a.at[i, "close"] if a.at[i, "close"] else 1.0
        tick = float(tick_of(np.array([px / scale]))[0]) * scale
        last = len(a) - 1
        row.update(status="OPEN", entry_date=dates[i + 1], entry_price=px / scale, days=int(last - i))
        for h in HORIZONS:
            if i + h <= last:
                row[f"ret{h}"] = _ret(px, C[i + h], tick)
        if ewc is not None and i + 20 <= last and dates[i] in ewc.index and dates[i + 20] in ewc.index:
            row["bench20"] = float((ewc[dates[i + 20]] / ewc[dates[i]] - 1) * 100)
        j, sells, why = _path(O, H, L, C, i, entry=px, max_hold=40, stop=px * 0.9, target=px * 1.2)
        if why == "END_OF_DATA":
            row.update(r40_status="OPEN", r40_ret_cons=_ret(px, C[j], tick), r40_ret_main=net_pct(px, [(1.0, C[j])], COST_MAIN, tick))
        else:
            row.update(r40_status="CLOSED", r40_exit_date=dates[j], r40_reason=why,
                       r40_ret_cons=net_pct(px, sells, COST_CONS, tick), r40_ret_main=net_pct(px, sells, COST_MAIN, tick))
        if ewc is not None and dates[i] in ewc.index and dates[j] in ewc.index:
            row["bench40"] = float((ewc[dates[j]] / ewc[dates[i]] - 1) * 100)
        if all(row.get(f"ret{h}") is not None for h in HORIZONS) and row["r40_status"] == "CLOSED":
            row["status"] = "CLOSED"
        out.append(row)
    return pd.DataFrame(out, columns=POS_COLS)


def _avg(x):
    x = pd.to_numeric(x, errors="coerce").dropna()
    return f"{x.mean():+.2f}%（{len(x)}）" if len(x) else "—"


def summary_table(pos: pd.DataFrame) -> list[str]:
    L = ["| 來源 | 訊號 | 已進場 | 5日平均（筆） | 10日平均（筆） | 20日平均（筆） | 同期全市場20日 | 40日規則已出場 | 40日規則平均 | 勝率 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    if not len(pos):
        return L + ["| （尚無資料） | | | | | | | | | |"]
    for src, p in pos.groupby("source", sort=True):
        ent = p[p["status"].isin(["OPEN", "CLOSED"])]
        c = ent[ent["r40_status"] == "CLOSED"]
        rc = pd.to_numeric(c["r40_ret_cons"], errors="coerce")
        L.append(f"| {src} | {len(p)} | {len(ent)} | {_avg(ent['ret5'])} | {_avg(ent['ret10'])} | {_avg(ent['ret20'])} | "
                 f"{_avg(ent['bench20'])} | {len(c)} | {_avg(rc)} | {(rc > 0).mean():.0%} |" if len(c) else
                 f"| {src} | {len(p)} | {len(ent)} | {_avg(ent['ret5'])} | {_avg(ent['ret10'])} | {_avg(ent['ret20'])} | "
                 f"{_avg(ent['bench20'])} | 0 | — | — |")
    return L
