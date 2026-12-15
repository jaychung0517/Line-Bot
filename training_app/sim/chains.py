"""櫃買中心「產業價值鏈資訊平台」對照表：代碼 → [[產業鏈, 細項], …]。

平台沒有資料介面，只能讀網頁；所以每週由 GitHub Actions 抓一次存成 ic_chain.json（隨 repo 部署），
頁面與 15:40 補價只讀這個檔。抓到的產業鏈或代碼數量太少（網站改版、被擋）就不覆寫舊檔、回傳失敗。

用法：cd training_app && python -m sim.chains --out sim/ic_chain.json
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = "https://ic.tpex.org.tw/"
DEFAULT_PATH = Path(__file__).with_name("ic_chain.json")
MIN_CHAINS = 40     # 2026-12 平台有 47 條產業鏈
MIN_CODES = 1500    # 2026-12 約 2,485 個代碼（含外國企業）
MAX_FAILED = 1      # 首頁列出的產業鏈最多允許幾條抓不到（被擋或回錯誤頁）

_CHAIN = re.compile(r"introduce\.php\?ic=([A-Z0-9]{4})")
_NAME = re.compile(r">([^<>]{1,60}?)產業鏈簡介")
_BLOCK = re.compile(r'<div id="companyList_[A-Za-z0-9]+" title="([^"]*)"')
_CODE = re.compile(r"company_basic\.php\?stk_code=(\w+)")


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Line-Bot sim chain map)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def chain_codes(index_html: str) -> list[str]:
    return list(dict.fromkeys(_CHAIN.findall(index_html)))


def parse_chain_page(html: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """回傳（產業鏈名稱, [(細項, [代碼…]), …]）；同一細項在頁面出現兩次（隱藏／顯示），只取一次。"""
    m = _NAME.search(html)
    name = m.group(1).split("&gt;")[-1].strip() if m else ""   # 麵包屑「產業價值鏈資訊平台 &gt; 人工智慧產業鏈簡介」
    marks = list(_BLOCK.finditer(html))
    segs: dict[str, list[str]] = {}
    for i, b in enumerate(marks):
        body = html[b.end(): marks[i + 1].start() if i + 1 < len(marks) else len(html)]
        codes = segs.setdefault(b.group(1).strip(), [])
        for c in _CODE.findall(body):
            if c not in codes:
                codes.append(c)
    return name, [(s, cs) for s, cs in segs.items() if s]


def crawl(fetch=_fetch, sleep: float = 1.0) -> dict[str, list[list[str]]]:
    out: dict[str, list[list[str]]] = {}
    for ic in chain_codes(fetch(BASE + "index.php")):
        try:
            name, segs = parse_chain_page(fetch(f"{BASE}introduce.php?ic={ic}"))
        except Exception as e:  # noqa: BLE001 — 一條失敗不影響其他條；總數不足時 main 會拒絕寫檔
            print(f"{ic}：抓取失敗 {type(e).__name__}")
            continue
        for seg, codes in segs:
            for c in codes:
                pair = [name or ic, seg]
                if pair not in out.setdefault(c, []):
                    out[c].append(pair)
        if sleep:
            time.sleep(sleep)
    return out


def format_chain(pairs: list[list[str]]) -> str:
    """[[鏈, 細項], …] → 「鏈：細項1／細項2；鏈2：細項」（細項名稱本身可能含「、」，所以用「／」分隔）。"""
    groups: dict[str, list[str]] = {}
    for chain, seg in pairs:
        groups.setdefault(chain, []).append(seg)
    return "；".join(f"{c}：{'／'.join(s)}" for c, s in groups.items())


def load_chains(path=DEFAULT_PATH) -> dict[str, str]:
    """代碼 → 格式化後的產業鏈文字；檔案不存在或壞掉回傳空 dict（欄位留白，不影響買賣）。"""
    try:
        codes = json.loads(Path(path).read_text(encoding="utf-8"))["codes"]
        return {str(c): format_chain(p) for c, p in codes.items()}
    except Exception:  # noqa: BLE001
        return {}


def main(argv=None, fetch=_fetch, sleep: float = 1.0) -> int:
    ap = argparse.ArgumentParser(description="抓櫃買產業價值鏈對照表")
    ap.add_argument("--out", default=str(DEFAULT_PATH))
    out = Path(ap.parse_args(argv).out)
    try:
        index = fetch(BASE + "index.php")
    except Exception as e:  # noqa: BLE001
        print(f"首頁抓取失敗 {type(e).__name__}: {e}")
        return 1
    n_chains = len(chain_codes(index))
    data = crawl(lambda u: index if u.endswith("index.php") else fetch(u), sleep)
    n_ok = len({pair[0] for pairs in data.values() for pair in pairs})   # 真的解析出公司的產業鏈
    print(f"首頁產業鏈 {n_chains} 條、抓到 {n_ok} 條、代碼 {len(data)} 個")
    if n_ok < max(MIN_CHAINS, n_chains - MAX_FAILED) or len(data) < MIN_CODES:
        print(f"數量低於門檻（產業鏈至少 {MIN_CHAINS} 條且最多漏 {MAX_FAILED} 條、代碼 {MIN_CODES}），"
              f"可能網站改版或被擋，不覆寫 {out}")
        return 1
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    out.write_text(json.dumps({"updated": today, "source": BASE, "codes": dict(sorted(data.items()))},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"已寫入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
