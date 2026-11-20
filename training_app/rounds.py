"""Persistent first-stage training rounds; leave historical practice_views intact.

A round selects at most 200 verified TRAIN/success cases from the currently
published private catalog. Choices and completion are scoped to that round,
rather than preventing previously seen cases from appearing ever again.
"""
import hashlib
import random
from datetime import datetime, timezone

from logic import case_class, study_split

STAGE1 = "第一階段｜成功組"
ROUND_LIMIT = 200


def case_key(row):
    """Catalog identity: source provenance hash + anonymous chart ID."""
    return row["dataset_sha"], row["chart_id"]


def pool_fingerprint(rows):
    data = "\n".join(f"{a}|{b}" for a, b in sorted(case_key(r) for r in rows))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _eligible(rows):
    if not rows:
        raise ValueError("目前沒有可用的成功訓練案例")
    keys = []
    for row in rows:
        if study_split(row) != "TRAIN" or case_class(row) != "success":
            raise ValueError("非成功 TRAIN 案例不可加入第一階段")
        key = case_key(row)
        if not isinstance(key[0], str) or len(key[0]) != 64 or not key[1]:
            raise ValueError("案例資料集識別值不合法")
        keys.append(key)
    if len(keys) != len(set(keys)):
        raise ValueError("圖庫案例識別值重複")
    return keys


def latest_round(conn, reviewer, mode=STAGE1):
    """Read the latest round including cases already viewed on any device."""
    header = conn.execute(
        """SELECT round_no, started_utc, pool_sha256
        FROM training_rounds
        WHERE reviewer=? AND mode=?
        ORDER BY round_no DESC LIMIT 1""", (reviewer, mode),
    ).fetchone()
    if header is None:
        return None
    number, started, source_hash = header
    rows = conn.execute(
        """SELECT position, dataset_sha, chart_id, viewed_utc
        FROM training_round_items
        WHERE reviewer=? AND mode=? AND round_no=?
        ORDER BY position""", (reviewer, mode, number),
    ).fetchall()
    if not rows:
        raise ValueError("訓練輪次索引不完整")
    return {
        "round_no": int(number),
        "started_utc": started,
        "pool_sha256": source_hash,
        "items": [
            {
                "position": int(position),
                "dataset_sha": sha,
                "chart_id": chart_id,
                "viewed_utc": viewed_utc,
            }
            for position, sha, chart_id, viewed_utc in rows
        ],
    }


def start_round(conn, reviewer, mode, pool, *, limit=ROUND_LIMIT, rng=None):
    """Persist a fresh randomly ordered batch in one transaction.

    Prefer least-seen items across previous rounds. The preference is not a
    rule that forbids repeats: after all cases have been used, re-use them
    in random order. Caller commits this transaction through RecordStore.
    """
    if mode != STAGE1:
        raise ValueError("目前僅第一階段成功組支援重新開始訓練")
    if not reviewer or len(reviewer) > 48:
        raise ValueError("學員代號不合法")
    if not isinstance(limit, int) or limit < 1 or limit > ROUND_LIMIT:
        raise ValueError("單輪題數必須介於 1～200")
    keys = _eligible(pool)
    numbers = conn.execute(
        """SELECT dataset_sha, chart_id, COUNT(*)
           FROM training_round_items
           WHERE reviewer=? AND mode=? AND viewed_utc<>''
           GROUP BY dataset_sha, chart_id""", (reviewer, mode),
    ).fetchall()
    prior_counts = {(sha, cid): int(count) for sha, cid, count in numbers}
    rnd = rng if rng is not None else random.SystemRandom()
    shuffled = list(keys)
    rnd.shuffle(shuffled)
    # Stable sort: ties are already randomized. Cases never viewed are first.
    shuffled.sort(key=lambda key: prior_counts.get(key, 0))
    selected = shuffled[:min(limit, len(shuffled))]
    rnd.shuffle(selected)

    latest = conn.execute(
        """SELECT COALESCE(MAX(round_no), 0)
        FROM training_rounds WHERE reviewer=? AND mode=?""", (reviewer, mode),
    ).fetchone()[0]
    round_no = int(latest) + 1
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO training_rounds
        (reviewer, mode, round_no, started_utc, pool_sha256)
        VALUES (?, ?, ?, ?, ?)""",
        (reviewer, mode, round_no, now, pool_fingerprint(pool)),
    )
    for position, (sha, cid) in enumerate(selected, 1):
        conn.execute(
            """INSERT INTO training_round_items
            (reviewer, mode, round_no, position, dataset_sha, chart_id, viewed_utc)
            VALUES (?, ?, ?, ?, ?, ?, '')""",
            (reviewer, mode, round_no, position, sha, cid),
        )
    return {"round_no": round_no, "count": len(selected)}


def mark_viewed(conn, reviewer, round_no, dataset_sha, chart_id, mode=STAGE1):
    """Idempotent completion after explicitly revealing the answer."""
    result = conn.execute(
        """UPDATE training_round_items
        SET viewed_utc=?
        WHERE reviewer=? AND mode=? AND round_no=?
          AND dataset_sha=? AND chart_id=? AND viewed_utc=''""",
        (datetime.now(timezone.utc).isoformat(),
         reviewer, mode, round_no, dataset_sha, chart_id),
    )
    return bool(result.rowcount)
