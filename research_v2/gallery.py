"""V2 圖庫共用工具：讀取行情（含官方還原係數）、從即時繪圖案例包輸出 PNG 樣張。

案例標籤見 research_v2/labels.py；案例包見 research_v2/live_pack.py；
繪圖程式與訓練 App 共用 training_app/kline_render.py（版面比照 V1.3 圖庫 v2）。

用法（輸出樣張）
  python -m research_v2.gallery --pack live_pack_v1.zip --out DIR --n 2
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def load_prices(data: Path, factors: Path) -> pd.DataFrame:
    """普通股日 K（排除 00 開頭 ETF、91xx 存託憑證），合併官方除權息／減資係數 factor。"""
    px = pd.read_parquet(data / "stock_daily.parquet",
                         columns=["code", "date", "open", "high", "low", "close", "volume"])
    px = px[px["code"].str.fullmatch(r"[1-9]\d{3}") & ~px["code"].str.startswith("91")]
    px = px.drop_duplicates(["code", "date"]).sort_values(["code", "date"]).reset_index(drop=True)
    f = pd.read_parquet(factors)
    px = px.merge(f, on=["code", "date"], how="left")
    px["factor"] = px["factor"].fillna(1.0)
    return px


def main():
    sys.path.insert(0, str(ROOT / "training_app"))
    import kline_render
    from live_gallery import parse_pack
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--ids", nargs="*")
    a = ap.parse_args()
    rows, windows = parse_pack(Path(a.pack).read_bytes())
    if a.ids:
        rows = [r for r in rows if r["chart_id"] in a.ids]
    out = Path(a.out)
    for r in rows[:a.n]:
        for view, fn in (("blind", kline_render.render_blind), ("reveal", kline_render.render_reveal)):
            p = out / view / f"{r['chart_id']}_{view}_v2.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(fn(windows[r["chart_id"]], r))
    print(min(a.n, len(rows)), "cases rendered")


if __name__ == "__main__":
    main()
