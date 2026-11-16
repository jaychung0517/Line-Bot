"""Offline pilot gallery loader and deterministic, non-overlapping study pools."""
import csv
import hashlib
import io
import json
import random
import zipfile

HOLDOUT = frozenset({"CH_0003", "CH_0005", "CH_0012", "CH_0013"})
EXPECTED_SCHEMA = "V13_32_CHARTS_E0_E3_8MODES_8SUCC_8FAIL"
INDEX = "qa/chart_index_PRIVATE_spoiler.csv"
MANIFEST = "qa/final_manifest_SHA256.json"
MAX_ZIP = 30_000_000
MAX_DECOMPRESSED = 45_000_000


def sha256(blob):
    return hashlib.sha256(blob).hexdigest()


def load_gallery(blob):
    """Return rows and image bytes. Results are never put in the blind image output."""
    if not blob or len(blob) > MAX_ZIP or not zipfile.is_zipfile(io.BytesIO(blob)):
        raise ValueError("ZIP 不存在、格式錯誤或檔案超過 30MB")
    with zipfile.ZipFile(io.BytesIO(blob)) as arc:
        if sum(x.file_size for x in arc.infolist()) > MAX_DECOMPRESSED:
            raise ValueError("解壓縮後檔案過大")
        names = set(arc.namelist())
        if INDEX not in names or MANIFEST not in names:
            raise ValueError("缺少私人結果索引或來源 manifest")
        manifest = json.loads(arc.read(MANIFEST))
        if manifest.get("schema") != EXPECTED_SCHEMA:
            raise ValueError("案例資料集版本不符；目前只支援 2026-11-16 的 16 案例")
        if sha256(arc.read(INDEX)) != manifest["files"].get(INDEX):
            raise ValueError("私人結果索引 SHA256 不符")
        reader = csv.DictReader(io.StringIO(arc.read(INDEX).decode("utf-8-sig")))
        rows = list(reader)
        if len(rows) != 16 or len(set(r["chart_id"] for r in rows)) != 16:
            raise ValueError("案例必須是 16 個互不重複的事件")
        images = {}
        for r in rows:
            cid = r["chart_id"]
            for mode in ("blind", "reveal"):
                path = r[f"{mode}_image"]
                if not path.startswith(f"{mode}/") or ".." in path or path not in names:
                    raise ValueError(f"{cid} 圖片路徑錯誤")
                raw = arc.read(path)
                digest = sha256(raw)
                if digest != manifest["files"].get(path) or digest != r[f"{mode}_sha256"]:
                    raise ValueError(f"{cid} 圖片 SHA256 不符")
                images[(cid, mode)] = raw
            group = r["market_group"]
            if group not in {"SUCCESS_8MODE_GE2R", "FAILURE_8MODE_LT0R"}:
                raise ValueError(f"{cid} 結果組別不支援")
        if sum(r["market_group"].startswith("SUCCESS") for r in rows) != 8:
            raise ValueError("成功案例數不是 8")
        if not HOLDOUT.issubset({r["chart_id"] for r in rows}):
            raise ValueError("固定驗收集缺少必要事件")
        return rows, images, sha256(arc.read(MANIFEST))


def pools(rows):
    train = [r for r in rows if r["chart_id"] not in HOLDOUT]
    return {
        "第一階段｜成功組": [r for r in train if r["market_group"].startswith("SUCCESS")],
        "第二階段｜成功組": [r for r in train if r["market_group"].startswith("SUCCESS")],
        "第二階段｜失敗組": [r for r in train if r["market_group"].startswith("FAILURE")],
        "第三階段｜進階組（待擴充）": [],
        "實戰驗收｜匿名混合": [r for r in rows if r["chart_id"] in HOLDOUT],
    }


def stable_order(rows, mode):
    items = list(rows)
    random.Random(f"pilot16-v1|{mode}").shuffle(items)
    return items


def is_success(row):
    return row["market_group"] == "SUCCESS_8MODE_GE2R"
