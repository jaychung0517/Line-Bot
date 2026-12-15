"""Streamlit Cloud 從 GitHub 更新程式時，已載入記憶體的模組不一定會跟著重載：
新版頁面 import 舊版模組會出現 ImportError（例如 2026-12-15 停損單上線時）。
頁面一開始呼叫 drop_stale：套件資料夾裡有任何 .py 比載入時間新，就把整個套件從 sys.modules 丟掉，
接下來的 import 會重新讀檔。套件的 __init__.py 要記 LOADED_AT（沒有＝更早的舊版，一律當成過期）。
"""
from __future__ import annotations

import sys
from pathlib import Path


def drop_stale(package: str, folder: Path) -> bool:
    """套件已載入且 folder 下有比載入時間新的 .py → 丟掉套件與所有子模組，回傳 True。"""
    pkg = sys.modules.get(package)
    if pkg is None:
        return False
    loaded = getattr(pkg, "LOADED_AT", 0.0)
    if all(p.stat().st_mtime <= loaded for p in Path(folder).rglob("*.py")):
        return False
    for name in [m for m in sys.modules if m == package or m.startswith(package + ".")]:
        del sys.modules[name]
    return True
