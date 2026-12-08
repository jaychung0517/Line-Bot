"""重建主題指數「當時」的成分股名單（不用事後名單，避免後見之明）。

做法：以 ETF 揭露的最新完整持股為錨點，往回逐次套用臺灣指數公司定期審核公告（納入／刪除）反推，
每一步檢查成分股數是否等於指數規定檔數。

來源（皆公開）：
- 臺灣指數公司 技術公告（定審結果 PDF）：https://backend.taiwanindex.com.tw/api/downloadFile/TechnicalNotices/{id}/tw
- ETF 全部持股（錨點）：MoneyDJ 個別 ETF 全部持股頁

用法：python -m research.theme_etf_backtest.src.build_constituents --raw RAW_DIR
輸出：data/constituents.csv（index, effective_date, stock_id）、data/source_manifest.csv（sha256）
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
UA = "Mozilla/5.0"

INDICES = {
    # 臺灣指數公司特選臺灣上市上櫃 FactSet 5G+通訊指數（2025 年起更名科技龍頭通訊）；國泰 00881 追蹤
    "tech_leaders": dict(name="FactSet 5G+通訊／科技龍頭通訊指數（00881）", etf="00881", n=30,
                         launch="2020-08-17",
                         notices=[425, 472, 524, 588, 643, 697, 779, 851, 941, 1015, 1130, 1227, 1335]),
    # 臺灣指數公司特選臺灣上市上櫃 FactSet 優選 AI 50 指數；凱基 00952 追蹤
    "ai50": dict(name="FactSet 優選 AI 50 指數（00952）", etf="00952", n=50, launch="2024-05-30",
                 notices=[960, 1044, 1152, 1253, 1362]),
}


def get(url: str, out: Path) -> Path:
    if not out.is_file():
        subprocess.run(["curl", "-s", "-m", "60", "-A", UA, "-o", str(out), url], check=True)
        time.sleep(1)
    return out


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def parse_notice(pdf: Path) -> dict:
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
    flat = re.sub(r"[ \t]*\n[ \t]*", "", txt)               # 換行會把代號切斷（例：699↵6 力領科技）
    m = re.search(r"亦即自\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", flat)
    eff = pd.Timestamp(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    def codes(label):
        mm = re.search(label + r"[（(]\s*(\d+)\s*[)）][:：]?(.*?)(?=成分股刪除|成分股納入|\*註|如欲取得|$)", flat)
        if not mm:
            return int(0), []
        c = re.findall(r"(\d{4,6})\s*(?=[一-鿿A-Za-z])", mm.group(2))
        return int(mm.group(1)), c

    na, add = codes("成分股納入")
    nd, dele = codes("成分股刪除")
    assert na == len(add) and nd == len(dele), (pdf, na, add, nd, dele)
    return dict(effective=eff, add=add, delete=dele)


def holdings(etf: str, raw: Path) -> tuple[list[str], str]:
    p = get(f"https://www.moneydj.com/ETF/X/Basic/Basic0007B.xdjhtm?etfid={etf}.TW", raw / f"holdings_{etf}.html")
    s = p.read_text(encoding="utf-8", errors="ignore")
    date = re.search(r"資料日期：(\d{4}/\d\d/\d\d)", s).group(1)
    return sorted(set(re.findall(r"\((\d{4,6})\.TW\)", s)) - {etf}), date      # 排除頁首的 ETF 本身


def build(raw: Path) -> pd.DataFrame:
    raw.mkdir(parents=True, exist_ok=True)
    rows, man = [], []
    for key, ix in INDICES.items():
        cur, hdate = holdings(ix["etf"], raw)
        man.append((f"holdings_{ix['etf']}.html", f"ETF 全部持股 {hdate}", sha(raw / f"holdings_{ix['etf']}.html")))
        notes = []
        for i in ix["notices"]:
            p = get(f"https://backend.taiwanindex.com.tw/api/downloadFile/TechnicalNotices/{i}/tw", raw / f"notice_{i}.pdf")
            man.append((p.name, f"臺灣指數公司技術公告 {i}", sha(p)))
            notes.append(parse_notice(p))
        notes.sort(key=lambda r: r["effective"])
        members = set(cur)
        last = notes[-1]
        # 錨點持股日期可能落在最近一次定審的過渡期 → 直接套用最近一次定審的結果
        if pd.Timestamp(hdate.replace("/", "-")) >= last["effective"]:
            members = (members - set(last["delete"])) | set(last["add"])
        print(f"{key}：錨點 {hdate} 持股 {len(cur)} 檔 → 定審後名單 {len(members)} 檔（規定 {ix['n']}）")
        assert len(members) == ix["n"], (key, len(members))
        # 往回反推：期間 [effective_k, effective_{k+1}) 的名單
        periods = [(last["effective"], sorted(members))]
        for k in range(len(notes) - 1, -1, -1):
            nt = notes[k]
            missing = set(nt["add"]) - members
            assert not missing, (key, nt["effective"], "納入但不在之後名單", missing)
            members = (members - set(nt["add"])) | set(nt["delete"])
            start = notes[k - 1]["effective"] if k > 0 else pd.Timestamp(ix["launch"])
            assert len(members) == ix["n"], (key, nt["effective"], len(members))
            periods.append((start, sorted(members)))
        for eff, mem in periods:
            rows += [(key, eff.date().isoformat(), s) for s in mem]
    df = pd.DataFrame(rows, columns=["index", "effective_date", "stock_id"]).sort_values(
        ["index", "effective_date", "stock_id"])
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    df.to_csv(out / "constituents.csv", index=False)
    pd.DataFrame(man, columns=["file", "source", "sha256"]).to_csv(out / "source_manifest.csv", index=False)
    print(df.groupby(["index", "effective_date"]).size().to_string())
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    build(Path(ap.parse_args().raw))
