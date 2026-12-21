"""大盤策略頁（價位看板）套件。LOADED_AT：載入時間，頁面用來判斷 Streamlit Cloud 更新程式後記憶體裡的模組是否過期（見 fresh_modules.py）。

規則不複製：觸發價、配置、原因呼叫 repo 根目錄的 index_strategy，回測呼叫 research_index；
所以這裡把 repo 根目錄加到 sys.path 最後面（不蓋掉 training_app 自己的模組）。"""
from pathlib import Path
import sys
import time

LOADED_AT = time.time()

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.append(_ROOT)
