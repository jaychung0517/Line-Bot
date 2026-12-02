"""產生 K 線圖用的精簡中文字型（Noto Sans CJK TC，SIL OFL 1.1）。

只保留 kline_render.py 會用到的字（程式內所有非 ASCII 字元）＋全部可列印 ASCII，
讓 Streamlit 雲端不必安裝系統中文字型。修改 kline_render.py 的中文文字後請重跑：

  python training_app/fonts/make_subset.py /path/NotoSansCJK-Regular.ttc /path/NotoSansCJK-Bold.ttc

來源 TTC 第 3 個字型為「Noto Sans CJK TC」（Debian／Ubuntu 套件 fonts-noto-cjk）。
"""
import sys
from pathlib import Path

from fontTools import subset

HERE = Path(__file__).resolve().parent
RENDER = HERE.parent / "kline_render.py"
EXTRA = "０１２３４５６７８９＋－．，、。：；（）「」・％"


def needed_text():
    src = RENDER.read_text(encoding="utf-8")
    cjk = {c for c in src if ord(c) > 127}
    ascii_ = {chr(i) for i in range(32, 127)}
    return "".join(sorted(cjk | ascii_ | set(EXTRA)))


def make(src_ttc, out_name):
    opts = subset.Options()
    opts.font_number = 3  # Noto Sans CJK TC
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    font = subset.load_font(src_ttc, opts)
    s = subset.Subsetter(opts)
    s.populate(text=needed_text())
    s.subset(font)
    out = HERE / out_name
    subset.save_font(font, str(out), opts)
    print(out.name, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    make(sys.argv[1], "NotoSansCJKtc-Subset-Regular.otf")
    make(sys.argv[2], "NotoSansCJKtc-Subset-Bold.otf")
