# 第八輪：選擇權與其他角度

先設 `IDX_RAW IDX_US IDX_TX IDX_FX`（見 r7/README），TXO 資料夾含 `txo_YYYY.csv.gz` 與 `contracts.csv.gz`（原始資料不提交）。

- `eng8.py` 任意資產引擎；`optsim.py` 選擇權引擎；`realpx.py` 真實價格；`oos.py` 模型價樣本外。
- `nonopt.py`、`dual.py`、`pcr.py`：選擇權以外。`optrun.py`、`optrun2.py`：O1～O6。
- `gates.py`、`gates_p5.py`、`placebo.py`、`spa.py`：門檻檢查。`oosrun.py`、`oosrun2.py`、`tw90.py`：樣本外。
- `capital.py`、`margin.py`：口數與保證金。`recheck_p1.py`、`recheck_p5.py`：獨立重算（用 v1_review 的程式）。
- `realpx.py` 的快取與部分輸出路徑寫死在 `/home/user/r8`，換環境要改。
