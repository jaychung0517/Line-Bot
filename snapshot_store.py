"""每日盤後快照：本地原子存檔、維持最近 N 個實際掃描交易日。

重要：GitHub Actions 的 runner 會消失，必須由 workflow git commit/push 或寫入資料庫。
此模組不主動操作 GitHub，也不保存密鑰。
"""
from __future__ import annotations
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
from typing import Any

DEFAULT_FOLDER = "snapshots"


def _date(d: str) -> dt.date:
    return dt.date.fromisoformat(d)


def list_snapshot_files(folder: str = DEFAULT_FOLDER) -> list[Path]:
    path = Path(folder)
    return sorted(p for p in path.glob("????-??-??.json") if _is_date(p.stem))


def _is_date(s: str) -> bool:
    try:
        _date(s)
        return True
    except ValueError:
        return False


def load_snapshot(path: str | Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or "records" not in data:
        raise ValueError("快照格式錯誤")
    return data


def recent_snapshots(folder: str = DEFAULT_FOLDER, limit: int = 30) -> list[dict[str, Any]]:
    return [load_snapshot(p) for p in reversed(list_snapshot_files(folder)[-limit:])]


def save_snapshot(
    trade_date: str,
    run_at: str,
    records: list[dict[str, Any]],
    *,
    coverage: float,
    total_universe: int,
    scanned: int,
    mode: str,
    min_coverage: float = 0.80,
    folder: str = DEFAULT_FOLDER,
    keep_days: int = 30,
    quote_source: str = "MIS",
) -> Path | None:
    """不合格/盤中/更早執行不得覆蓋當天已確認快照。

    限制：此處的 30 個是「有快照的交易日期」，不能代表缺失交易日也已完整掃描。
    """
    _date(trade_date)
    if mode != "confirmed" or not (0 <= coverage <= 1) or coverage < min_coverage:
        return None
    if total_universe < 1 or scanned < 1 or scanned > total_universe:
        return None
    if not isinstance(records, list):
        raise TypeError("records 必須是 list")
    path = Path(folder); path.mkdir(parents=True, exist_ok=True)
    output = path / f"{trade_date}.json"
    if output.exists():
        old = load_snapshot(output)
        if str(old.get("time", "")) >= run_at or float(old.get("coverage", 0)) > coverage:
            return None
    dedup: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        code = str(record.get("stock_code", "")).strip()
        strategy = str(record.get("strategy", "")).strip()
        if not code or not strategy:
            continue
        item = dict(record)
        item["stock_code"] = code
        item["strategy"] = strategy
        dedup[(code, strategy)] = item
    doc = {
        "schema_version": 1, "date": trade_date, "time": run_at,
        "timezone": "Asia/Taipei", "status": mode,
        "coverage": round(coverage, 5), "total_universe": total_universe,
        "scanned": scanned, "quote_source": quote_source,
        "records": list(dedup.values()),
    }
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path, prefix=".tmp-", suffix=".json", delete=False) as tmp:
        json.dump(doc, tmp, ensure_ascii=False, indent=2, allow_nan=False, default=str)
        temp_path = Path(tmp.name)
    try:
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)
    for stale in list_snapshot_files(folder)[:-max(1, keep_days)]:
        stale.unlink()
    return output
