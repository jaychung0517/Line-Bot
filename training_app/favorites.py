"""Private stage-one TRAIN-success favorites, independent of training rounds.

Favorites are the user's *subjective blind-chart recognition labels*. Their
frequencies are descriptive only: they are not a backtested trading signal.
No validation/failure/advanced case can enter this table through these APIs.
"""
import csv
import io
import json
import re
import unicodedata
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
MAX_TAGS_PER_CASE = 24
# Reuse existing training_favorites.tags_json / note; no new migration.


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


def normalize_reason_tag(text):
    """Normalize the typed reason into a reusable label without truncating."""
    if not isinstance(text, str):
        raise ValueError("辨識原因必須是文字")
    label = re.sub(r"\s+", " ", text).strip()
    if len(label) > MAX_NOTE_LENGTH:
        raise ValueError("辨識原因不能超過 180 字")
    if any(unicodedata.category(c).startswith("C") for c in label):
        raise ValueError("辨識原因含有不支援的控制字元")
    return label


def _distinct_tags(labels):
    result, seen = [], set()
    for raw in labels:
        try:
            label = normalize_reason_tag(raw)
        except ValueError:
            continue
        if not label or label.casefold() in seen:
            continue
        result.append(label)
        seen.add(label.casefold())
        if len(result) >= MAX_TAGS_PER_CASE:
            break
    return tuple(result)


def _decode_tags(serialized):
    try:
        tags = json.loads(serialized or "[]")
    except (TypeError, ValueError):
        return ()
    if not isinstance(tags, list):
        return ()
    return _distinct_tags(tags)


def favorite_tag_options(saved_favorites, eligible_rows):
    """Fixed tags plus this reviewer's reusable labels from eligible favorites.

    Prior custom tags and saved blind reasons both become selectable options.
    """
    options = list(FAVORITE_TAGS)
    seen = {label.casefold() for label in options}
    for row in visible_favorites(eligible_rows, saved_favorites):
        details = saved_favorites[case_key(row)]
        for raw in (*details["tags"], details["note"]):
            try:
                label = normalize_reason_tag(raw)
            except ValueError:
                continue
            if label and label.casefold() not in seen:
                options.append(label)
                seen.add(label.casefold())
    return tuple(options)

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
    """Save blind-chart reasons, automatically turning them into custom tags.

    Custom labels must already belong to this reviewer, or equal the submitted
    note. They are kept in the same private favorites table (no migration).
    """
    _validate_reviewer(reviewer)
    sha, cid = _validate_case(row)
    if not isinstance(tags, (tuple, list)) or len(tags) > MAX_TAGS_PER_CASE:
        raise ValueError("辨識特徵格式不符合要求")
    if not isinstance(note, str) or len(note) > MAX_NOTE_LENGTH:
        raise ValueError("備註不能超過 180 字")
    normalized_note = normalize_reason_tag(note)
    existing = list_favorites(conn, reviewer)
    allowed = {t.casefold(): t for t in FAVORITE_TAGS}
    for details in existing.values():
        for candidate in (*details["tags"], details["note"]):
            try:
                valid = normalize_reason_tag(candidate)
            except ValueError:
                continue
            if valid and valid.casefold() not in allowed:
                allowed[valid.casefold()] = valid
    chosen, seen = [], set()
    for candidate in tags:
        valid = normalize_reason_tag(candidate)
        canonical = allowed.get(valid.casefold())
        if not canonical or valid.casefold() in seen:
            raise ValueError("包含重複或未允許的辨識特徵")
        chosen.append(canonical)
        seen.add(valid.casefold())
    if normalized_note and normalized_note.casefold() not in seen:
        chosen.append(allowed.get(normalized_note.casefold(), normalized_note))
    if len(chosen) > MAX_TAGS_PER_CASE:
        raise ValueError("單張案例標籤數量超過上限")
    normalized = json.dumps(chosen, ensure_ascii=False)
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
    return [(label, counts[label])
            for label in favorite_tag_options(saved_favorites, eligible_rows)
            if counts[label]]


def favorite_tag_pair_counts(saved_favorites, eligible_rows):
    """Descriptive overlap of built-in and custom blind-pattern tags."""
    eligible_keys = {case_key(r) for r in eligible_rows
                     if study_split(r) == "TRAIN" and case_class(r) == "success"}
    counts = Counter()
    order = {tag: i for i, tag in enumerate(
        favorite_tag_options(saved_favorites, eligible_rows))}
    for key, details in saved_favorites.items():
        if key not in eligible_keys:
            continue
        ordered_tags = sorted(
            (tag for tag in details["tags"] if tag in order),
            key=lambda tag: order[tag],
        )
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
        w.writerow([key[0], key[1], _safe_csv_cell("|".join(details["tags"])),
                    _safe_csv_cell(details["note"]), details["marked_utc"]])
    return out.getvalue().encode("utf-8-sig")
