# 模擬下單頁｜Google 授權與 Streamlit 密鑰設定

模擬下單頁要寫入雲端硬碟的「我的觀察清單」（測試期是「模擬下單_測試」）。
觀察清單是 **GitHub 影子掃描那組 Google 授權**建立的；那組授權（`drive.file` 範圍）只能存取自己建立的檔案。型態訓練現有的授權是另一組、而且唯讀，寫不進去。GitHub 上存的密碼讀不回來，所以要在自己的電腦用**同一個 OAuth 用戶端**再產生一組授權，貼到 Streamlit。

- 新授權不會讓 GitHub 那組失效，兩組可以同時使用。
- 範圍一樣只有 `drive.file`：只能碰這個用戶端自己建立的檔案，看不到你雲端硬碟的其他檔案。
- 那個用戶端已是正式版（影子掃描從 12/2 起每天成功寫入，超過 7 天沒過期），新授權不會每週過期。
- 任何密鑰、Token 都不要貼到聊天、截圖或 GitHub。

整個流程約 10 分鐘，分四步。

---

## 第 1 步｜Google Cloud：啟用 Sheets API、取得用戶端 JSON

1. 打開 https://console.cloud.google.com/ ，用 jaychung0517 帳號登入。
2. 左上角專案選單，選**當初給 GitHub 備份用的那個專案**（建立時建議命名為「TW Stock Research Backup」之類）。
   - 認法：左側「Google Auth Platform」→「資料存取權」只有 `.../auth/drive.file` 一個範圍；型態訓練用的那個專案則是 `drive.readonly`。不要選錯。
3. 啟用 Google Sheets API（只要做一次）：
   左側選單「API 和服務」→「程式庫」→ 搜尋 **Google Sheets API** → 點進去 → 按「啟用」。已經啟用的話會顯示「管理」，就不用再按。
4. 確認發布狀態：「Google Auth Platform」→「目標對象」，發布狀態應該是「**正式版**（In production）」。如果是「測試中」，請先停下來告訴我。
5. 取得用戶端 JSON：
   - 如果電腦裡還留著當初下載的 `client_secret_XXXX.json`（Desktop app 類型），直接用它，跳到第 2 步。
   - 沒有的話：「Google Auth Platform」→「用戶端」→ 點那個「電腦版應用程式（Desktop app）」用戶端。
     - 有下載 JSON 的按鈕 → 下載。
     - 沒有（Google 現在不再顯示舊的用戶端密鑰）→ 按「新增密鑰」（Add secret），建立後下載 JSON。新增密鑰不會影響 GitHub 正在用的舊密鑰。

## 第 2 步｜Windows：產生新的授權

在你本機的 Line-Bot 資料夾開 PowerShell：

```powershell
git switch main
git pull origin main
py -3.13 -m pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib
py -3.13 -m research_backtest.drive_oauth_setup --oauth-client-json "C:\Users\你的帳號\Downloads\client_secret_XXXX.json" --existing-folder-id 1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp
```

- `py -3.13` 換成你電腦上的 Python 指令（例如 `python`）也可以。
- 路徑換成第 1 步那個 JSON 的實際位置。
- **不要加 `--configure-github`**：加了會改掉 GitHub 上的密鑰（雖然新的也能用，但沒必要動它）。
- `--existing-folder-id` 是研究資料夾「TW_Volume_Research_Auto_Upload」的 ID，加上它就不會另外建新資料夾。

執行後瀏覽器會打開：

1. 選 jaychung0517 帳號。
2. 如果出現「Google 尚未驗證這個應用程式」：按「進階」→「前往（應用程式名稱）（不安全）」。這是你自己的應用程式，可以放心。
3. 授權畫面只會要求「查看、編輯、建立及刪除這個應用程式所使用的 Google 雲端硬碟檔案」，按「繼續」／「允許」。

成功後 PowerShell 會顯示：

```
GitHub values written locally (DO NOT SHARE): C:\Users\你的帳號\.tw_volume_research\drive_oauth_secrets.json
Reused original app-created private Drive backup folder (no duplicate folder created):
https://drive.google.com/drive/folders/1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp
```

程式會在那個資料夾放一個 `oauth_upload_probe.txt` 測試檔，可以刪掉。

## 第 3 步｜貼到 Streamlit Secrets

1. 用記事本打開 `C:\Users\你的帳號\.tw_volume_research\drive_oauth_secrets.json`，裡面有四個值。
2. 打開 https://share.streamlit.io/ → My apps → 型態訓練那個 App（`training_app/app.py`）→ 右邊「⋮」→ **Settings** → **Secrets**。
3. **原本的內容全部保留**（Supabase、訓練圖庫那些），在最後面加上：

```toml
# 模擬下單：寫入雲端硬碟（與 GitHub 影子掃描同一個 OAuth 用戶端）
TW_VOLUME_GDRIVE_CLIENT_ID = "貼上 JSON 裡 TW_VOLUME_GDRIVE_CLIENT_ID 的值"
TW_VOLUME_GDRIVE_CLIENT_SECRET = "貼上 TW_VOLUME_GDRIVE_CLIENT_SECRET 的值"
TW_VOLUME_GDRIVE_REFRESH_TOKEN = "貼上 TW_VOLUME_GDRIVE_REFRESH_TOKEN 的值"
TW_VOLUME_GDRIVE_FOLDER_ID = "1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp"
# test＝寫入「模擬下單_測試」並顯示重置鈕；測試期結束改成 live＝寫入「我的觀察清單」
SIM_SHEET_MODE = "test"
```

4. 每個值都要用英文雙引號包起來，前後不要有空白。按 **Save**。
5. 貼好之後，把電腦裡的 `drive_oauth_secrets.json` 刪掉（Streamlit 已經存了一份）。`client_secret_XXXX.json` 留著也可以，但不要分享。

## 第 4 步｜確認部署分支

推送名單每天 13:35 會 commit 到 GitHub 的 `main` 分支，App 讀的是部署分支上的檔案，所以 App 必須從 `main` 部署。

在 Streamlit「My apps」列表或 App 的設定裡，看這個 App 的儲存庫／分支／主程式，確認是：

- 儲存庫：`jaychung0517/Line-Bot`
- 分支：`main`
- 主程式：`training_app/app.py`

如果分支不是 `main`，請告訴我，我再改用別的方式讀推送名單。

---

## 之後

- 模擬下單頁完成並合併後，打開 App 上方選「模擬下單」就會自動建立「模擬下單_測試」試算表。
- 如果頁面顯示授權錯誤：多半是值貼錯（多了空白或少了引號），或第 1 步選錯專案。重做第 2、3 步即可。
- 測試期結束：把 `SIM_SHEET_MODE` 改成 `"live"` 並 Save，就會改寫入「我的觀察清單」，重置按鈕同時消失。
- 股價來源：日 K 用 FinMind。FinMind 收盤後還沒更新當天（上櫃股常晚好幾個小時）時，改用證交所／櫃買中心的每日收盤行情補上當天那一根，補價、停損檢查、K 線圖都用它；交易所網站暫時連不上時，就等 FinMind 更新後（打開頁面或隔天 15:40）再補。

---

## 產業欄位（2026-12-15 起）

觀察清單多了兩欄，不用另外設定：

| 欄 | 表頭 | 內容 | 來源 |
|---|---|---|---|
| J | 產業 | 官方產業別，例如「半導體業」「電子零組件業」「生技醫療業」 | FinMind 股票基本資料（免費），歸類規則與研究程式相同 |
| K | 產業鏈 | 櫃買中心產業價值鏈的細分類，例如「人工智慧：運算設備；電腦及週邊設備：伺服器」 | 櫃買「產業價值鏈資訊平台」，一檔可能屬於多條鏈；只供參考 |

- **何時寫入：** 按「買入」時一起寫；舊列或當時查不到的，頁面打開和每天 15:40 補價格時會補上（只補空白的格子，已經有內容的不覆寫，手動改壞的列不碰）。
- **表頭：** 原本 9 欄的表會自動在 J1、K1 加上「產業」「產業鏈」。如果 J1 或 K1 已經放了你自己的東西，程式不會覆寫，會顯示表頭不符；請把那兩格清空，或把自己的欄位移到 N 欄以後（L、M 欄是停損用的）。
- **查不到時：** ETF、剛上市或資料源暫時失敗，欄位會留白，下次再補，不影響買賣。
- **產業鏈對照表：** 存在 `training_app/sim/ic_chain.json`，GitHub Actions「模擬下單：更新櫃買產業鏈對照表」每週日凌晨 02:17（台北）自動重抓並 commit 到 `main`；網站改版抓到的數量太少時會失敗、保留舊表。需要立刻更新可在 Actions 頁手動執行。
- **怎麼看：** 圖表上方的灰色標籤是產業；「已出場」頁的「依產業」可展開看各產業的筆數、勝率、平均報酬率。

---

## 停損單（2026-12-15 起）

模擬實際用券商條件單掛停損：進場就設好，碰到就成交。獲利出場仍是按「賣出」，以按下那天的收盤價成交。

| 情況 | 賣出價 |
|---|---|
| 當天最低價碰到停損價（開盤在停損價以上） | 停損價 |
| 開盤就低於停損價（跳空跌破） | 開盤價 |
| 沒碰到 | 不賣，繼續持有 |

- **怎麼設：** 「今日訊號」買入時可填「停損價」（選填），從開盤成交那天起生效；「模擬庫存」每筆有「設定停損／修改停損」，從下一個交易日起生效，留白或按「清除停損」就取消。
- **規則：** 停損價要低於最新收盤價。停損一直有效，直到觸發、修改或清除。已生效的停損在交易日收盤資料出來前（約 14:30）不能修改或清除，因為原停損當天仍有效；收盤後修改時，如果原停損當天已被碰到，會照原停損出場、不改。同一天按了賣出又碰到停損，以停損為準（盤中先發生）。跌停鎖死賣不掉的情況不另外處理，照規則以開盤價出場。
- **何時檢查：** 打開頁面時與每天 15:40 補價格時，用日 K 檢查；觸發後自動填賣出日期、賣出價、報酬率，備註加上「停損 X 觸發」。
- **試算表欄位：** L「停損價」、M「停損生效日」。原本 11 欄的表會自動加上這兩個表頭。在表上手動填停損價、生效日留白時，程式會補上下一個交易日（不回溯）。**直接在表上改停損價時，請把 M 欄生效日清空**，否則新的停損價會從舊的生效日算起，可能用已經發生的 K 棒立刻觸發；建議用頁面的「修改停損」。這兩格填了認不出來的內容，那一列會被當成手動改壞，只顯示不寫入。
- **畫面：** 庫存列表與圖上方顯示停損價（還沒生效時標「MM/DD 起」），K 線圖畫一條停損虛線；「已出場」裡停損出場的那筆標「停損」。
