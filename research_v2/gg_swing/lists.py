"""GG 波段：證交所／櫃買中心官方歷史處置股與注意股公告（規格 §1、§2）。

來源（公開查詢頁 JSON；原始回應存檔並記 SHA256）
  TWSE 處置有價證券   rwd/zh/announcement/punish?startDate=YYYYMMDD&endDate=YYYYMMDD&response=json
  TWSE 注意有價證券   rwd/zh/announcement/notice?...
  TPEx 處置有價證券   www/zh-tw/bulletin/disposal（POST startDate=YYYY/MM/DD&endDate=...&response=json）
  TPEx 注意有價證券   www/zh-tw/bulletin/attention
證交所擋雲端 IP，於 GitHub Actions 執行（.github/workflows/gg_swing_lists.yml）。

輸出
  disposal.csv   market, code, announce_date, start, end      （處置期間，起訖含首尾）
  attention.csv  market, code, date                           （被公布注意的交易日）
用法
  python -m research_v2.gg_swing.lists fetch --raw DIR [--markets twse,tpex] [--start 2016-01] [--end 2026-11]
  python -m research_v2.gg_swing.lists parse --raw DIR --out DIR
  python -m research_v2.gg_swing.lists backup --dist DIR --parent DRIVE_FOLDER_ID   （Actions；備份到 Drive／GG波段回測）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

UA = {"User-Agent": "Mozilla/5.0 research-v2"}
SOURCES = {
    ("twse", "disposal"): "https://www.twse.com.tw/rwd/zh/announcement/punish",
    ("twse", "attention"): "https://www.twse.com.tw/rwd/zh/announcement/notice",
    ("tpex", "disposal"): "https://www.tpex.org.tw/www/zh-tw/bulletin/disposal",
    ("tpex", "attention"): "https://www.tpex.org.tw/www/zh-tw/bulletin/attention",
}


def months(start: str, end: str) -> list[pd.Timestamp]:
    return list(pd.period_range(start, end, freq="M").to_timestamp())


def _request(market: str, url: str, d0: pd.Timestamp, d1: pd.Timestamp) -> urllib.request.Request:
    if market == "twse":
        q = urllib.parse.urlencode({"startDate": d0.strftime("%Y%m%d"), "endDate": d1.strftime("%Y%m%d"),
                                    "response": "json"})
        return urllib.request.Request(f"{url}?{q}", headers=UA)
    body = urllib.parse.urlencode({"startDate": d0.strftime("%Y/%m/%d"), "endDate": d1.strftime("%Y/%m/%d"),
                                   "response": "json"}).encode()
    return urllib.request.Request(url, data=body, headers=UA)


def _get(req, tries=4) -> bytes:
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            json.loads(b)
            return b
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            time.sleep(20 * (k + 1))
    raise RuntimeError("fetch failed: " + req.full_url)


def fetch(raw: Path, markets=("twse", "tpex"), start="2016-01", end="2026-11", pause=3.0):
    raw.mkdir(parents=True, exist_ok=True)
    man_path = raw / "manifest.json"
    manifest = json.loads(man_path.read_text()) if man_path.exists() else {}
    for (market, kind), url in SOURCES.items():
        if market not in markets:
            continue
        for m in months(start, end):
            name = f"{market}_{kind}_{m:%Y%m}.json"
            if name in manifest and (raw / name).exists():
                continue
            d1 = m + pd.offsets.MonthEnd(0)
            b = _get(_request(market, url, m, d1))
            (raw / name).write_bytes(b)
            manifest[name] = {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
            man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True))
            print(name, len(b), flush=True)
            time.sleep(pause)
    return manifest


def roc_date(s) -> str | None:
    """'105/01/28'、'1050128'、'105年01月28日'、'2016/01/28'、'20160128' → '2016-01-28'。"""
    if s is None:
        return None
    t = re.sub(r"\s", "", str(s))
    m = re.search(r"(\d{2,4})[/\-年.](\d{1,2})[/\-月.](\d{1,2})", t) or re.search(r"^(\d{2,4}?)(\d{2})(\d{2})$", t)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    if y < 1911:
        y += 1911
    return f"{y:04d}-{mo:02d}-{d:02d}"


def roc_period(s) -> tuple[str | None, str | None]:
    parts = re.split(r"[~～至－]|－|—", str(s))
    dates = [roc_date(p) for p in parts if roc_date(p)]
    return (dates[0], dates[-1]) if dates else (None, None)


def _tables(body: dict) -> list[tuple[list, list]]:
    if "tables" in body:
        return [(t.get("fields") or [], t.get("data") or []) for t in body["tables"]]
    return [(body.get("fields") or [], body.get("data") or [])]


def _col(fields, *keys):
    for k in keys:
        for idx, f in enumerate(fields):
            if k in str(f):
                return idx
    return None


def parse_file(path: Path) -> tuple[list[dict], list[dict]]:
    market, kind = path.stem.split("_")[:2]
    body = json.loads(path.read_text())
    disp, att = [], []
    for fields, rows in _tables(body):
        ci = _col(fields, "代號")
        if ci is None:
            continue
        if kind == "disposal":
            ai, pi = _col(fields, "公布日期", "日期"), _col(fields, "處置起", "起訖", "起迄", "期間")
            for r in rows:
                code = str(r[ci]).strip()
                if not re.fullmatch(r"\w{4,6}", code):
                    continue
                s, e = roc_period(r[pi]) if pi is not None else (None, None)
                disp.append({"market": market, "code": code, "announce_date": roc_date(r[ai]) if ai is not None
                             else None, "start": s, "end": e})
        else:
            di = _col(fields, "公告日期", "公布日期", "日期")
            for r in rows:
                code = str(r[ci]).strip()
                if re.fullmatch(r"\w{4,6}", code) and di is not None:
                    att.append({"market": market, "code": code, "date": roc_date(r[di])})
    return disp, att


def parse(raw: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    disp, att = [], []
    for f in sorted(raw.glob("*_*_*.json")):
        d, a = parse_file(f)
        disp += d
        att += a
    dd = pd.DataFrame(disp, columns=["market", "code", "announce_date", "start", "end"]).drop_duplicates()
    aa = pd.DataFrame(att, columns=["market", "code", "date"]).dropna().drop_duplicates()
    dd.sort_values(["start", "code"]).to_csv(out / "disposal.csv", index=False)
    aa.sort_values(["date", "code"]).to_csv(out / "attention.csv", index=False)
    cover = {}
    for f in sorted(raw.glob("*_*_*.json")):
        market, kind, ym = f.stem.split("_")
        cover.setdefault(f"{market}_{kind}", []).append(ym)
    print("disposal", len(dd), "attention", len(aa))
    for k, v in cover.items():
        print(k, v[0], "~", v[-1], len(v), "months")
    return dd, aa


def disposal_days(disposal: pd.DataFrame) -> dict[str, list[tuple[str, str]]]:
    """code → [(start, end)]；缺起訖者略過。"""
    out: dict[str, list] = {}
    for r in disposal.dropna(subset=["start", "end"]).itertuples():
        out.setdefault(str(r.code), []).append((r.start, r.end))
    return out


def in_disposal(periods: dict, code: str, date: str) -> bool:
    return any(s <= date <= e for s, e in periods.get(code, ()))


DRIVE_SUBFOLDER = "GG波段回測"


def backup(dist: Path, parent: str) -> dict:
    """dist（raw/ 與解析後 CSV）打包上傳到 Drive：parent／GG波段回測。同名就地更新，上傳後核對 MD5。
    憑證只從環境變數讀取（TW_VOLUME_GDRIVE_*），沿用 repo 既有 OAuth（drive.file）。"""
    import tarfile

    from research_v2.shadow.drive import ensure_folder, service_from_env, upload_files
    files_ = sorted(dist.glob("raw/*_*_*.json"))
    span = f"{files_[0].stem.split('_')[-1]}_{files_[-1].stem.split('_')[-1]}" if files_ else "empty"
    tar = dist / f"gg_swing_lists_{span}.tar"
    with tarfile.open(tar, "w") as t:
        for f in sorted(dist.rglob("*")):
            if f.is_file() and f != tar:
                t.add(f, arcname=str(f.relative_to(dist)))
    paths = [tar] + [dist / n for n in ("disposal.csv", "attention.csv") if (dist / n).exists()]
    svc = service_from_env()
    done = upload_files(svc, paths, parent, DRIVE_SUBFOLDER)
    for p in paths:
        fid = done[p.name][1]
        remote = svc.files().get(fileId=fid, fields="md5Checksum").execute().get("md5Checksum")
        local = hashlib.md5(p.read_bytes()).hexdigest()
        if remote != local:
            raise RuntimeError(f"MD5 不一致：{p.name} {remote} != {local}")
        print(p.name, done[p.name][0], "MD5 一致", local)
    return done


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--raw", required=True)
    f.add_argument("--markets", default="twse,tpex")
    f.add_argument("--start", default="2016-01")
    f.add_argument("--end", default="2026-11")
    p = sub.add_parser("parse")
    p.add_argument("--raw", required=True)
    p.add_argument("--out", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--dist", required=True)
    b.add_argument("--parent", required=True)
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(Path(a.raw), tuple(a.markets.split(",")), a.start, a.end)
    elif a.cmd == "parse":
        parse(Path(a.raw), Path(a.out))
    else:
        backup(Path(a.dist), a.parent)


if __name__ == "__main__":
    main()
