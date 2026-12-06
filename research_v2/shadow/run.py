"""影子掃描主程式：補跑未掃描的交易日 → 新增訊號 → 更新所有部位 → 寫 CSV 與摘要。

輸出（out_dir，workflow 會推送到 shadow-signals 分支並上傳 Drive）
  signals.csv    每筆訊號（不重複：rule＋code＋date）
  positions.csv  每筆訊號的追蹤結果（每次重算）
  runs.csv       每次執行紀錄（掃描了哪些日期、覆蓋率、狀態）
  summary.md     各規則成績與最近訊號
  ext_signals.csv／ext_positions.csv  主選股程式盤後快照與「我的觀察清單」的訊號與追蹤（累積保存）
  laoyu_positions.csv  老余破底翻（標準／ICT／互換）的結構出場追蹤（每次重算；訊號也併入 ext_*）
用法：python -m research_v2.shadow.run --out DIR [--backfill-from 2026-11-14] [--snapshots snapshots] [--watchlist CSV]
      [--laoyu laoyu_signals]
"""
import argparse
import datetime
import inspect
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.features import pit_adjusted
from research_v2.mainline.report_r2 import ew_index
from research_v2.shadow.external import (EXT_COLS, merge_signals, parse_code, snapshot_signals, summary_table, track_external,
                                        watchlist_signals)
from research_v2.shadow.rules import RULES, frames_to_panel, funnel, signals_asof
from research_v2.shadow.track import update_positions

try:                                    # 老余破底翻追蹤（獨立模組；壞掉不影響其他追蹤）
    from research_v2.shadow import laoyu_track
except Exception as _e:  # noqa: BLE001
    print(f"老余破底翻追蹤停用：{_e}")
    laoyu_track = None

MIN_COVERAGE = 0.8
RULES_VERSION = "2026-12-02d"   # 規則或資料處理改變時更新：舊版本掃過的日期會重新掃描
BACKFILL_FROM = "2026-11-14"
RESEARCH_REF = {"R1C1": "研究期 2017–2026 保守成本每筆平均 +3.47%（538 筆）",
                "R2A": "研究期保守成本每筆平均 +9.75%，同期等權全市場 +9.01%（alpha ≈ 0）",
                "R2B": "研究期保守成本每筆平均 +7.95%，同期等權全市場 +7.30%（alpha ≈ 0）"}
STATUS_TXT = {"PENDING": "等待隔日", "NO_ENTRY_GAP": "隔日開高未買", "NO_FILL": "限價未成交", "LIMIT_UP": "開盤漲停未買",
              "OPEN": "持有中", "CLOSED": "已出場", "NO_DATA": "無資料"}


def _read(path: Path, **kw) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"code": str}, **kw) if path.exists() else pd.DataFrame()


def run(provider, out_dir: Path, backfill_from: str = BACKFILL_FROM, now=None, snapshots_dir=None,
        watchlist_csv=None, laoyu_dir=None) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    ext_old = _read(out / "ext_signals.csv")
    snap = snapshot_signals(snapshots_dir) if snapshots_dir else pd.DataFrame(columns=EXT_COLS)
    want = set(ext_old["code"].astype(str)) if len(ext_old) else set()
    want |= set(snap["code"].astype(str))
    laoyu_rec = pd.DataFrame()
    if laoyu_dir and laoyu_track:
        try:
            laoyu_rec = laoyu_track.load_records(laoyu_dir)
            want |= set(laoyu_rec["code"].astype(str))
        except Exception as e:  # noqa: BLE001
            print(f"老余破底翻紀錄讀取失敗：{e}")
    if watchlist_csv and Path(watchlist_csv).exists():
        want |= {parse_code(x) for x in pd.read_csv(watchlist_csv, dtype=str).get("代碼", pd.Series(dtype=str)).fillna("")}
    if "extra_codes" in inspect.signature(provider.load).parameters:
        data = provider.load(extra_codes=sorted(c for c in want if c))
    else:
        data = provider.load()
    sig_old = _read(out / "signals.csv")
    runs = _read(out / "runs.csv")
    panel = frames_to_panel(data["frames"]) if data["frames"] else pd.DataFrame()
    asof = panel["date"].max() if len(panel) else None
    scanned = set()
    if len(runs) and "scanned_list" in runs and "version" in runs:
        same = runs[runs["version"].astype(str) == RULES_VERSION]
        for v in same["scanned_list"].dropna().astype(str):
            scanned |= {x for x in v.split(";") if x}
    status, note, new = "OK", "", []
    todo = []
    today = data.get("today") or asof
    include_today = True
    if not data.get("market_open", True):
        status, note, include_today = "NO_TODAY_BAR", "今日行情未取得（休市或盤後過晚）；只補跑今天以前的日期", False
    elif data.get("coverage", 1.0) < MIN_COVERAGE:
        status, include_today = "LOW_COVERAGE", False
        note = f"今日資料覆蓋率 {data.get('coverage', 0):.0%} < {MIN_COVERAGE:.0%}，今天不產生訊號；只補跑今天以前的日期"
    if asof is not None:
        all_dates = sorted(d for d in panel["date"].unique()
                           if backfill_from <= d <= asof and (include_today or d < today))
        todo = [d for d in all_dates if d not in scanned]
        for d in todo:
            s = signals_asof(panel, data.get("taiex"), d)
            if len(s):
                new.append(s)
    if todo:
        fn = funnel(panel, todo[-1])
        note = (note + "；" if note else "") + (
            f"事件漏斗（{todo[-1]}）：股票 {fn['stocks']}、爆量紅K {fn['spike_red']}、流動性 {fn['liquid']}、"
            f"乾淨 {fn['clean']}、暖機 {fn['warm252']}、20日首次 {fn['first_in_20d']}；"
            f"流動性事件觀察窗內旗標 {fn['flags']}；當日旗標列 {fn['flag_rows_today']}；"
            f"刪除的全市場零量日 {panel.attrs.get('dropped_dates', [])}")
    sig_new = pd.concat(new, ignore_index=True) if new else pd.DataFrame()
    if len(sig_new):
        sig_new["name"] = sig_new["code"].map(data.get("names", {}))
    if not len(sig_new):
        sigs = sig_old
    elif not len(sig_old):
        sigs = sig_new
    else:
        sigs = pd.concat([sig_old, sig_new], ignore_index=True)
    if len(sigs):
        sigs = sigs.drop_duplicates(["rule", "code", "date"], keep="first").sort_values(["date", "rule", "code"])
    sigs.to_csv(out / "signals.csv", index=False) if len(sigs) else pd.DataFrame(
        columns=["rule", "code", "date", "t_close", "name"]).to_csv(out / "signals.csv", index=False)
    pos = pd.DataFrame()
    ew = ew_index(pit_adjusted(panel)) if len(panel) else None
    if len(sigs) and len(panel):
        pos = update_positions(sigs, panel, data.get("taiex"), ew)
        pos["name"] = pos["code"].map(dict(zip(sigs["code"], sigs.get("name", sigs["code"]))))
    pos.to_csv(out / "positions.csv", index=False)
    names = data.get("names", {})
    ext_new = [snap]
    if len(laoyu_rec):
        ext_new.append(laoyu_track.laoyu_ext_signals(laoyu_rec))
    if watchlist_csv:
        ext_new.append(watchlist_signals(watchlist_csv, today or (asof or "9999-12-31"), names))
    ext = merge_signals(ext_old, ext_new)
    if len(ext) and "name" in ext:
        ext["name"] = [n if isinstance(n, str) and n else names.get(c, "") for c, n in zip(ext["code"], ext["name"])]
    ext.to_csv(out / "ext_signals.csv", index=False)
    ext_pos = pd.DataFrame()
    extra = data.get("extra_frames") or {}
    panel_all = pd.concat([panel, frames_to_panel(extra)], ignore_index=True) if extra and len(panel) else panel
    if len(ext) and len(panel):
        ext_pos = track_external(ext, panel_all, ew)
    ext_pos.to_csv(out / "ext_positions.csv", index=False)
    laoyu_pos = None
    if laoyu_dir and laoyu_track:
        try:
            laoyu_pos = laoyu_track.track_laoyu(laoyu_rec, panel_all, data.get("taiex"))
            laoyu_pos.to_csv(out / "laoyu_positions.csv", index=False)
        except Exception as e:  # noqa: BLE001
            print(f"老余破底翻追蹤失敗：{e}")
    run_row = {"run_utc": now.isoformat(timespec="seconds"), "version": RULES_VERSION, "asof": asof, "coverage": data.get("coverage"),
               "status": status, "scanned_dates": len(todo), "scanned_list": ";".join(todo),
               "new_signals": int(len(sig_new)), "note": note}
    runs = pd.concat([runs, pd.DataFrame([run_row])], ignore_index=True)
    runs.to_csv(out / "runs.csv", index=False)
    (out / "summary.md").write_text(summary(sigs, pos, runs, ext_pos, laoyu_pos), encoding="utf-8")
    return run_row


RUN_TXT = {"OK": "正常", "NO_TODAY_BAR": "沒有今日行情（休市或太晚執行）", "LOW_COVERAGE": "今日行情不足",
           "MARKET_CLOSED": "休市"}


def tw_time(utc) -> str:
    try:
        t = pd.Timestamp(utc).tz_convert("Asia/Taipei")
        return t.strftime("%Y-%m-%d %H:%M")
    except Exception:  # noqa: BLE001
        return str(utc or "—")


def _f(x, d=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{d}f}%"


def summary(sigs: pd.DataFrame, pos: pd.DataFrame, runs: pd.DataFrame, ext_pos: pd.DataFrame | None = None,
            laoyu_pos: pd.DataFrame | None = None) -> str:
    last = runs.iloc[-1] if len(runs) else {}
    L = ["# 影子掃描成績單", "",
         f"最後執行：{tw_time(last.get('run_utc'))}（台灣時間；資料日 {last.get('asof', '—')}，"
         f"{RUN_TXT.get(last.get('status'), last.get('status', '—'))}）", "",
         "> 報酬已扣成本（主成本：手續費 2.8 折＋證交稅；保守：全額手續費＋滑價）。"
         "「同期等權全市場」用來判斷賺的是選股還是大盤。", "",
         "## 各規則成績", "", "| 規則 | 訊號 | 已進場 | 已出場 | 已出場平均（保守） | 勝率 | 同期等權全市場 | 持有中 | 持有中平均（保守） | 研究期參考 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for rule, desc in RULES.items():
        p = pos[pos["rule"] == rule] if len(pos) else pd.DataFrame(columns=["status"])
        n = int((sigs["rule"] == rule).sum()) if len(sigs) else 0
        ent = p[p["status"].isin(["OPEN", "CLOSED"])]
        c = p[p["status"] == "CLOSED"]
        o = p[p["status"] == "OPEN"]
        L.append(f"| {rule} | {n} | {len(ent)} | {len(c)} | {_f(c['ret_cons'].mean() if len(c) else None)} | "
                 f"{(c['ret_cons'] > 0).mean():.0%} | {_f(c['bench_ew'].mean() if len(c) else None)} | {len(o)} | "
                 f"{_f(o['ret_cons'].mean() if len(o) else None)} | {RESEARCH_REF[rule]} |"
                 if len(c) else
                 f"| {rule} | {n} | {len(ent)} | 0 | — | — | — | {len(o)} | {_f(o['ret_cons'].mean() if len(o) else None)} | "
                 f"{RESEARCH_REF[rule]} |")
    L += ["", "規則說明：", ""] + [f"- **{k}**：{v}" for k, v in RULES.items()]
    L += ["", "## 最近 20 筆訊號", "", "| 訊號日 | 規則 | 代碼 | 名稱 | 狀態 | 進場日 | 進場價 | 持有天數 | 報酬（保守） | 同期等權全市場 | 出場原因 |",
          "|---|---|---|---|---|---|---:|---:|---:|---:|---|"]
    if len(pos):
        for _, r in pos.sort_values("date", ascending=False).head(20).iterrows():
            ep = f"{r['entry_price']:.2f}" if pd.notna(r.get("entry_price")) else "—"
            L.append(f"| {r['date']} | {r['rule']} | {r['code']} | {r.get('name') or ''} | {STATUS_TXT.get(r['status'], r['status'])} | "
                     f"{r.get('entry_date') or '—'} | {ep} | {int(r['days']) if pd.notna(r.get('days')) else '—'} | "
                     f"{_f(r.get('ret_cons'))} | {_f(r.get('bench_ew'))} | {r.get('exit_reason') or '—'} |")
    L += ["", "## 主選股程式與我的觀察清單（隔天開盤進場；報酬為保守成本）", ""] + summary_table(
        ext_pos if ext_pos is not None else pd.DataFrame())
    if laoyu_pos is not None and laoyu_track:
        L += ["", "## 老余破底翻（訊號日收盤進場；到一比一先賣一半、停損移到成本；報酬為保守成本）", ""]
        L += laoyu_track.summary_lines(laoyu_pos)
    L += ["", "## 最近 10 次執行", "",
          "每次影子掃描的紀錄。覆蓋率＝今天抓到行情的股票比例；掃描日數＝這次掃描（含補跑）的交易日數。", "",
          "| 執行時間（台灣） | 資料日 | 狀態 | 覆蓋率 | 掃描日數 | 新訊號 |", "|---|---|---|---:|---:|---:|"]
    for _, r in runs.tail(10).iloc[::-1].iterrows():
        cov = f"{float(r['coverage']):.0%}" if pd.notna(r.get("coverage")) else "—"
        L.append(f"| {tw_time(r['run_utc'])} | {r['asof']} | {RUN_TXT.get(r['status'], r['status'])} | {cov} | "
                 f"{r['scanned_dates']} | {r['new_signals']} |")
    return "\n".join(L) + "\n"


def main():
    from research_v2.shadow.data import ProductionProvider
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--backfill-from", default=BACKFILL_FROM)
    ap.add_argument("--snapshots", default=None)
    ap.add_argument("--watchlist", default=None)
    ap.add_argument("--laoyu", default=None)
    a = ap.parse_args()
    print(run(ProductionProvider(), Path(a.out), a.backfill_from, snapshots_dir=a.snapshots, watchlist_csv=a.watchlist,
              laoyu_dir=a.laoyu))


if __name__ == "__main__":
    main()
