# 第七輪探索程式

探索時的原始腳本，保留供查核；正式規則與主結果在上一層的 `strategies7.py`、`study7.py`。

- 執行：在本資料夾 `mkdir -p reg && PYTHONPATH=<repo 根目錄> python3 m1.py`；資料位置用環境變數 `IDX_RAW`、`IDX_US`、`IDX_TX`、`IDX_FX`（見 `core.load`）。
- `lab.py` 共用工具；`m*`、`g*`、`combo`、`ov` 為各改良方向，每組日報酬存到 `reg/`；`val`（逐年滾動、PBO）、`stat2`、`simp`（Reality Check、SPA、自助法）、`neigh`（參數鄰域）、`attrib`（虧損來源）、`tomstat`（月初效應）。
- 台指期分 K 先用 `../txday.py <年> <資料夾> <輸出>` 彙總成每日，再合併成一個 pickle。
