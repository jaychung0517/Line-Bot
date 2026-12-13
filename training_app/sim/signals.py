"""13:35 LINE 推送的個股名單：主程式盤後快照（snapshots/）＋老余破底翻（laoyu_signals/）。

分組順序與 LINE 相同；主程式組內依 sort_metric、老余依 rr 由大到小。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

GROUPS = [
    ("main", "low_surge", "低檔爆量轉強"),
    ("main", "spring", "低檔破底翻"),
    ("main", "fvg", "低檔FVG回踩"),
    ("main", "crt_single", "CRT單日長黑"),
    ("main", "crt_five", "CRT五日下跌"),
    ("main", "momentum", "動能突破"),
    ("main", "breakout", "高檔爆量突破"),
    ("laoyu", "std", "老余 標準破底翻"),
    ("laoyu", "ict", "老余 ICT破底翻"),
    ("laoyu", "swap", "老余 互換"),
]
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _snapshot(root: Path, day: str) -> list[dict]:
    try:
        snap = json.loads((root / "snapshots" / f"{day}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return snap.get("records", []) if snap.get("status") == "confirmed" else []


def _laoyu(root: Path, day: str) -> list[dict]:
    try:
        lines = (root / "laoyu_signals" / f"laoyu_{day}.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("_type") != "run":
            out.append(r)
    return out


def available_dates(root: Path) -> list[str]:
    root = Path(root)
    days = {p.stem for p in (root / "snapshots").glob("*.json") if DAY.fullmatch(p.stem) and _snapshot(root, p.stem)}
    days |= {p.stem[6:] for p in (root / "laoyu_signals").glob("laoyu_*.jsonl")
             if DAY.fullmatch(p.stem[6:]) and _laoyu(root, p.stem[6:])}
    return sorted(days, reverse=True)


def load_groups(root: Path, day: str) -> list[dict]:
    root = Path(root)
    src = {"main": (_snapshot(root, day), "section", "sort_metric"), "laoyu": (_laoyu(root, day), "pattern", "rr")}
    groups = []
    for kind, key, title in GROUPS:
        recs, field, metric = src[kind]
        rows = sorted((r for r in recs if r.get(field) == key), key=lambda r: -(r.get(metric) or 0))
        items, seen = [], set()
        for r in rows:
            code = str(r.get("stock_code", "")).strip()
            if code and code not in seen:
                seen.add(code)
                items.append([code, str(r.get("stock_name", "")).strip()])
        if items:
            groups.append({"title": title, "items": items})
    return groups


def tags_for(groups: list[dict], code: str) -> list[str]:
    return [g["title"] for g in groups if any(it[0] == code for it in g["items"])]
