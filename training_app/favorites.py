"""Private stage-one TRAIN-success favorites, independent of training rounds.

Favorites are the user's *subjective blind-chart recognition labels*. Their
frequencies are descriptive only: they are not a backtested trading signal.
No validation/failure/advanced case can enter this table through these APIs.
"""
import csv
import io
import json
from collections import Counter
from itertools import combinations
from datetime import datetime, timezone

from logic import case_class, study_split
from rounds import case_key

FAVORITE_TAGS = (
    "低檔橫盤整理",
    "低點逐步墊高",
    "均線收斂",
    "沿均線緩升",
    "量縮整理",
    "回測支撐",
    "突破壓力",
    "破底翻",
    "其他容易辨識特徵",
)
MAX_NOTE_LENGTH = 180


def _validate_reviewer(reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 48:
        raise ValueError("學員代號不合法")


def _validate_case(row):
    if study_split(row) != "TRAIN" or case_class(row) != "success":
        raise ValueError("我的最愛僅支援第一階段成功訓練案例")
    dataset_sha, chart_id = case_key(row)
    if (not isinstance(dataset_sha, str) or len(dataset_sha) != 64 or
            any(c not in "0123456789abcdef" for c in dataset_sha) or
            not isinstance(chart_id, str) or not chart_id.startswith("CH_")):
        raise ValueError("案例識別不合法")
    return dataset_sha, chart_id


def _decode_tags(serialized):
    try:
        tags = json.loads(serialized or "[]")
    except (TypeError, ValueError):
        return ()
    if not isinstance(tags, list):
        return ()
    return tuple(x for x in FAVORITE_TAGS if x in tags)


def list_favorites(conn, reviewer):
    """Read from PostgreSQL every fragment run so device sync is immediate."""
    _validate_reviewer(reviewer)
    rows = conn.execute(
        """SELECT dataset_sha, chart_id, tags_json, note, marked_utc
        FROM training_favorites WHERE reviewer=? ORDER BY marked_utc, chart_id""",
        (reviewer,),
    ).fetchall()
    return {
        (sha, cid): {
            "tags": _decode_tags(tags),
            "note": str(note or ""),
            "marked_utc": str(marked_utc),
        }
        for sha, cid, tags, note, marked_utc in rows
    }


def add_favorite(conn, reviewer, row):
    _validate_reviewer(reviewer)
    sha, cid = _validate_case(row)
    return bool(conn.execute(
        """INSERT INTO training_favorites
        (reviewer, dataset_sha, chart_id, tags_json, note, marked_utc)
        VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
        (reviewer, sha, cid, "[]", "", datetime.now(timezone.utc).isoformat()),
    ).rowcount)


def remove_favorite(conn, reviewer, row):
    _validate_reviewer(reviewer)
    sha, cid = _validate_case(row)
    return bool(conn.execute(
        """DELETE FROM training_favorites
        WHERE reviewer=? AND dataset_sha=? AND chart_id=?""",
        (reviewer, sha, cid),
    ).rowcount)


def save_favorite_features(conn, reviewer, row, tags, note):
    """Update only an already-favorited case, never create an implicit one."""
    _validate_reviewer(reviewer)
    sha, cid = _validate_case(row)
    if not isinstance(tags, (tuple, list)) or len(tags) > len(FAVORITE_TAGS):
        raise ValueError("辨識特徵格式不符合要求")
    if len(set(tags)) != len(tags) or any(tag not in FAVORITE_TAGS for tag in tags):
        raise ValueError("包含未允許的辨識特徵")
    if not isinstance(note, str) or len(note) > MAX_NOTE_LENGTH:
        raise ValueError("備註不能超過 180 字")
    normalized = json.dumps([t for t in FAVORITE_TAGS if t in tags], ensure_ascii=False)
    return bool(conn.execute(
        """UPDATE training_favorites SET tags_json=?, note=?
        WHERE reviewer=? AND dataset_sha=? AND chart_id=?""",
        (normalized, note, reviewer, sha, cid),
    ).rowcount)


def visible_favorites(approved_success_pool, saved_favorites):
    """Catalog gates, not a saved SQL row, determine what may be displayed."""
    return [
        row for row in approved_success_pool
        if study_split(row) == "TRAIN" and
           case_class(row) == "success" and
           case_key(row) in saved_favorites
    ]


def favorite_tag_counts(saved_favorites, eligible_rows):
    eligible_keys = {case_key(r) for r in eligible_rows
                     if study_split(r) == "TRAIN" and case_class(r) == "success"}
    counts = Counter()
    for key, details in saved_favorites.items():
        if key in eligible_keys:
            counts.update(details["tags"])
    return [(label, counts[label]) for label in FAVORITE_TAGS if counts[label]]


def favorite_tag_pair_counts(saved_favorites, eligible_rows):
    """Descriptive overlap among user-identified *blind* patterns only."""
    eligible_keys = {case_key(r) for r in eligible_rows
                     if study_split(r) == "TRAIN" and case_class(r) == "success"}
    counts = Counter()
    for key, details in saved_favorites.items():
        if key not in eligible_keys:
            continue
        ordered_tags = [tag for tag in FAVORITE_TAGS if tag in details["tags"]]
        counts.update(combinations(ordered_tags, 2))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def _safe_csv_cell(value):
    # Protect Excel/Sheets from formula injection in subjective user notes.
    if value and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_private_favorites_csv(saved_favorites, eligible_rows):
    """Anonymous export: no stock/date, spoiler, outcome, API key or PNG URL."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["dataset_sha", "chart_id", "blind_pattern_tags", "blind_note", "marked_utc"])
    for row in visible_favorites(eligible_rows, saved_favorites):
        key = case_key(row)
        details = saved_favorites[key]
        w.writerow([key[0], key[1], "|".join(details["tags"]),
                    _safe_csv_cell(details["note"]), details["marked_utc"]])
    return out.getvalue().encode("utf-8-sig")
