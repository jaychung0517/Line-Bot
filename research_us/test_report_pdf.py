from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("reportlab")
pytest.importorskip("matplotlib")
from pypdf import PdfReader

from research_us.report_pdf import FONT_PATH, build_pdf


def _curve(n, drift, seed):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, 0.01, n)
    return pd.DataFrame({"date": pd.bdate_range("2000-01-03", periods=n).strftime("%Y-%m-%d"),
                         "equity": np.cumprod(1 + r)})


@pytest.mark.skipif(not Path(FONT_PATH).exists(), reason="缺中文字型")
def test_build_pdf_portrait_with_sections(tmp_path):
    picks = pd.DataFrame({"年": [2000, 2001], "當年%": [-17.3, 5.0],
                          "選中": ["ema_b=60、band=0.02、dd=20、bottom_lever=1.5", "ema_b=150、band=0.05、dd=20、bottom_lever=2"]})
    picks = picks[["年", "選中", "當年%"]]
    d = {"hold": _curve(600, 0.0003, 1), 0.25: _curve(600, 0.0004, 2), 0.5: _curve(600, 0.0005, 3),
         ("picks", 0.25): picks, "last": "2026-12-09"}
    out = tmp_path / "r.pdf"
    build_pdf(d, out)
    rd = PdfReader(str(out))
    assert len(rd.pages) >= 6
    box = rd.pages[0].mediabox
    assert float(box.height) > float(box.width)  # 直式
    text = "".join(p.extract_text() for p in rd.pages)
    for key in ("研究初衷", "六輪研究過程", "最終結論", "規則卡", "限制"):
        assert key in text
    assert not list(tmp_path.glob("_chart_*.png"))  # 暫存圖已清掉
