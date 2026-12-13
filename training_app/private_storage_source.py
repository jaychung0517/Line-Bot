"""Validated, lazy image-only loading from a private Supabase Storage bucket.

No Storage key or catalog is sent to the browser. Never turn the bucket public.
The manifest is published LAST by the Drive Apps Script exporter after each
image is uploaded and hashed, and catalog.json is published LAST of all.
"""
import hashlib
import json
import re
from urllib.parse import quote, urlsplit

import requests

CATALOG_FORMAT = "KLINE_PRIVATE_CATALOG_V1"
PACK_FORMAT = "KLINE_PRIVATE_PACK_V1"
MAX_CATALOG_BYTES = 180_000
MAX_MANIFEST_BYTES = 600_000
MAX_IMAGE_BYTES = 3_000_000
MAX_CASES = 2400
MAX_PACKS = 100
MAX_ACTIVE_IMAGE_BYTES = 800_000_000
BUCKET_NAME = "kline-gallery-private"
PACK_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{3,50}")
CASE_ID_RE = re.compile(r"CH_[0-9]{4,8}")
HEX_RE = re.compile(r"[0-9a-f]{64}")
CATEGORIES = {
    "success", "failure", "normal", "boundary",
    "washout_rise", "lookalike_failure",
}
SPLITS = {"TRAIN", "VALIDATION"}


def _valid_source(url, key, bucket):
    p = urlsplit(url)
    if p.scheme != "https" or not (p.hostname or "").endswith(".supabase.co"):
        raise ValueError("Supabase URL 必須是正式 https://*.supabase.co 主機")
    if p.username or p.password or p.path.strip("/") or p.query:
        raise ValueError("Supabase URL 不可帶密碼、路徑或查詢參數")
    if not (key.startswith("sb_secret_") or key.startswith("eyJ")):
        raise ValueError("需要 Supabase 後端 Secret Key（不可使用 publishable/anon）")
    if bucket != BUCKET_NAME:
        raise ValueError("圖庫 bucket 名稱不符合私有圖庫設定")
    return url.rstrip("/")


def _headers(key):
    headers = {"apikey": key}
    if key.startswith("eyJ"):  # old service_role JWT
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _bytes(url, key, bucket, path, max_size):
    if not re.fullmatch(r"[a-zA-Z0-9_./-]+", path) or ".." in path or path.startswith("/"):
        raise ValueError("Storage 路徑無效")
    host = _valid_source(url, key, bucket)
    uri = f"{host}/storage/v1/object/authenticated/{quote(bucket)}/{quote(path, safe='/')}"
    resp = requests.get(uri, headers=_headers(key), timeout=(8, 25),
                        allow_redirects=False, stream=True)
    try:
        resp.raise_for_status()
        if resp.status_code != 200:
            raise ValueError("Storage 非預期回應")
        if int(resp.headers.get("content-length", 0)) > max_size:
            raise ValueError("Storage 物件超過上限")
        chunks, total = [], 0
        for chunk in resp.iter_content(64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_size:
                raise ValueError("Storage 物件超過上限")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        resp.close()


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _json_from_storage(url, key, bucket, path, max_size, expected_sha=None):
    blob = _bytes(url, key, bucket, path, max_size)
    if expected_sha is not None and _sha(blob) != expected_sha:
        raise ValueError("Supabase 圖庫索引 SHA256 不符合")
    try:
        return json.loads(blob.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Supabase 圖庫索引格式錯誤") from exc


def load_private_catalog(url, key, bucket=BUCKET_NAME):
    """Return all approved case metadata, never fetch images until needed.

    Existing original dataset hashes remain per-case, so switching the pilot
    from Google OAuth to Supabase does NOT reset prior PostgreSQL progress.
    """
    data = _json_from_storage(url, key, bucket, "catalog.json", MAX_CATALOG_BYTES)
    if data.get("format") != CATALOG_FORMAT or not isinstance(data.get("packs"), list):
        raise ValueError("Supabase 圖庫 catalog 格式不支援")
    packs = data["packs"]
    if not packs or len(packs) > MAX_PACKS:
        raise ValueError("圖庫批次數超出範圍")
    if sum(int(p.get("image_bytes", 0)) for p in packs) > MAX_ACTIVE_IMAGE_BYTES:
        raise ValueError("Supabase 訓練圖庫已超過規劃容量上限")
    rows, event_keys, global_ids, seen_packs = [], set(), set(), set()
    for p in packs:
        batch_id = p.get("batch_id", "")
        digest = p.get("manifest_sha256", "")
        if not PACK_ID_RE.fullmatch(batch_id) or not HEX_RE.fullmatch(digest):
            raise ValueError("圖庫批次識別或摘要格式錯誤")
        if batch_id in seen_packs:
            raise ValueError("圖庫 batch_id 重複")
        seen_packs.add(batch_id)
        manifest = _json_from_storage(
            url, key, bucket, f"packs/{batch_id}/manifest.json",
            MAX_MANIFEST_BYTES, digest)
        if manifest.get("format") != PACK_FORMAT or manifest.get("batch_id") != batch_id:
            raise ValueError("圖庫 manifest 與目錄不一致")
        dataset_sha = manifest.get("source_manifest_sha256", "")
        if not HEX_RE.fullmatch(dataset_sha):
            raise ValueError("圖庫缺少原始研究 manifest SHA")
        cases = manifest.get("cases")
        if not isinstance(cases, list) or len(cases) != p.get("case_count"):
            raise ValueError("圖庫案例數量與 catalog 不符")
        if len(cases) > 250:
            raise ValueError("單批案例數不得超過 250")
        for row in cases:
            cid = row.get("chart_id", "")
            category = row.get("case_class")
            split = row.get("split")
            if not CASE_ID_RE.fullmatch(cid) or category not in CATEGORIES or split not in SPLITS:
                raise ValueError("圖庫案例分類或分組異常")
            key_id = (dataset_sha, cid)
            if key_id in global_ids:
                raise ValueError("不同圖庫批次中出現重複紀錄鍵")
            global_ids.add(key_id)
            stock = str(row.get("code", "")).strip()
            event = str(row.get("T", "")).strip()
            if not stock or not re.fullmatch(r"\d{4,6}", stock) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event):
                raise ValueError("圖庫股票／事件日期格式錯誤")
            if (stock, event) in event_keys:
                raise ValueError("不同批次重複使用同一股票事件，可能洩漏驗收題")
            event_keys.add((stock, event))
            for view in ("blind", "reveal"):
                path = row.get(f"{view}_image", "")
                sha = row.get(f"{view}_sha256", "")
                prefix = f"packs/{batch_id}/{view}/"
                if (not isinstance(path, str) or not path.startswith(prefix)
                        or ".." in path or not path.endswith(".png")
                        or not HEX_RE.fullmatch(str(sha))):
                    raise ValueError("圖庫圖片路徑或 SHA256 不正確")
            row = dict(row)
            row["dataset_sha"] = dataset_sha
            row["batch_id"] = batch_id
            rows.append(row)
        if len(rows) > MAX_CASES:
            raise ValueError("訓練圖庫超過 2400 案例上限")
    return rows


def fetch_private_image(url, key, bucket, object_path, expected_sha):
    """Read a single PNG and validate it before displaying in Streamlit."""
    if not HEX_RE.fullmatch(str(expected_sha)):
        raise ValueError("圖片來源 SHA256 無效")
    image = _bytes(url, key, bucket, object_path, MAX_IMAGE_BYTES)
    if _sha(image) != expected_sha:
        raise ValueError("圖庫圖片驗證失敗，已停止顯示")
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("圖庫圖片不是有效 PNG")
    return image


def list_objects(url, key, bucket, prefix, limit=200):
    """列出私有 bucket 某資料夾下的檔名（不含子資料夾），用於讀取多個即時繪圖案例包。"""
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", prefix):
        raise ValueError("Storage 資料夾名稱無效")
    host = _valid_source(url, key, bucket)
    headers = {**_headers(key), "Content-Type": "application/json"}  # 與 _bytes 相同的認證方式
    resp = requests.post(f"{host}/storage/v1/object/list/{quote(bucket)}", headers=headers,
                         json={"prefix": prefix, "limit": limit, "offset": 0,
                               "sortBy": {"column": "name", "order": "asc"}},
                         timeout=(8, 25), allow_redirects=False)
    try:
        resp.raise_for_status()
        items = resp.json()
    finally:
        resp.close()
    if not isinstance(items, list):
        raise ValueError("Storage 列表格式錯誤")
    names = [i.get("name", "") for i in items if isinstance(i, dict) and i.get("id")]
    return [f"{prefix}/{n}" for n in names if re.fullmatch(r"[a-zA-Z0-9_.-]+", n)]
