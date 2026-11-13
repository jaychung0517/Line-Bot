# P0：證交所真實 1,278 筆股利決議來源資料的原始 SHA 恢復、正確日期與權益限制

依據使用者 Google Drive 原始《台股全市場爆量前型態與短線交易大型回測｜研究規格 V1.2》。這不是型態或未來 T+3／T+5 報酬研究，而是實際 R 倍數持股時必備的歷史股利來源證據建置。

## 官方合法來源與真實首批資料

[政府資料集 #31612「上市公司股利分派情形」](https://data.gov.tw/dataset/31612)，特定資料來源採用 **政府資料開放授權條款第 1 版**，上市公司董事會與股東會股利決議／擬議、現金與股票股利數額、決議進度與股利所屬期間。證交所 [OpenAPI `/opendata/t187ap45_L`](https://openapi.twse.com.tw/v1/opendata/t187ap45_L)。

[PR #112](https://github.com/jaychung0517/Line-Bot/pull/112) 新建 source-controlled source JSON/股利決議 CSV+品質門，923 項離線測試通過，主線 `4863f3031df3099a135ec895de90f669c77c84d4`，實際 [Action #43404976579](https://github.com/jaychung0517/Line-Bot/actions/runs/43404976579) 首階段真實資料只下載 **一次**：官方 OGD JSON **2,565,066 bytes，原始 SHA256 `7c36f16118d5a42cadf8fa9e859a3f6d599a0961e8bc724e021c8ae532af0999`**。兩個 GH Job 原始檔位元組 SHA 都驗證成功；但第一次的源解析器對其中**恰好一筆**董事會日期 `"0"` 誤視為不合法日期，正確 fail-closed `SOURCE_SCHEMA_OR_CONTENT_UNVERIFIED`，沒有把失敗資料變成虛假的分派／所得報酬。

**原始 ZIP 不受影響**，私人 GitHub [Artifact #14027021319](https://github.com/jaychung0517/Line-Bot/actions/runs/43404976579/artifacts/14027021319)，ZIP **329,839 bytes** SHA256 `460407f9bfebdc3cb9c82819c58320a1d0d4dca5dbc18e67b00b2d96fec66ffd`，內含且只有 `ogd31612_original_listed_dividend_decisions.json`、`manifest.json`、`quality_gate.json`。已上傳到使用者原本的 owner-private Drive `TW_Stock_Volume_Backtest`： https://drive.google.com/file/d/1UmwiP4pSGBlho3tacOJsSnlPLMYiOUO_/view，重新下載完整 ZIP 329,839 bytes 與原 GitHub ZIP **byte-for-byte 同一 SHA**。私人 Drive 長期保存已確認，毋須重新發市場 API 請求。

## 直接從同一份真實原始 JSON 觀察的內容

- 出表日期：原始 `1151112` = **2026-11-12**，是這份源資料當時的報表輸出日期，**不能**被誤當成每檔股票股利決議公布的時點；
- 原始 **1,278** 決議／擬議事件列，**1,116** 個原始上市證券代碼字串；**2025 股利年度 1,118 列、2026 股利年度 160 列**。這份來源絕非 2006–2026 全歷史股利，也不是所有已下市櫃的股利事件；
- 真實原始「董事會（擬議）股利分派日」**1,277 筆有有效日期、恰好 1 筆原始值 `"0"`**；該 `0` 正確意義為日期未知，應以 NULL/空值保留來源不確定性，不能轉成 1900-01-01 或其他假日期；
- 551 筆有股東會日期；927 筆至少一項來源**現金股利分派金額**大於零；78 筆至少一項來源**股票股利分派金額**大於零；其餘零數值按原始 Decimal 保存，空白與零不同；
- 提案階段分布：董事會決議 727、股東會確認 505、兩種現金決議搭配增資配股 33、董事會擬議 13（字串可能含官方 HTML break，保留原始，不當作已支付）。
- 原始 `1101B` 等特殊股代號存在，**不因 4 位/5 位字串就擅自確認為普通股**；公司代號與 issuer identity PIT 需另建歷史 crosswalk。

本次新增一個 **純離線**研究流程：從已封存的私人 GitHub ZIP下載真實原始檔並驗證固定完整 ZIP SHA／JSON SHA／官方 OGD 授權／原始 fail-closed gate，僅把 `"0"` 董事會日期視為未知；再計算完整 1,278 列 source-origin 負責任的 cash/stock decision csv，驗證 1,118/160 真實股利年度與上述 board/shareholder/cash/stock 來源筆數，保留 JSON 原始 SHA、來源報表日期和 `STOP_REVIEW_REQUIRED` 門。第二個 job **獨立再次從原私人 ZIP 重新算出每一個衍生 CSV/manifest/gate byte**，完全沒有新增第三方行情請求，通過後存回使用者私有 Drive 並重取原始結果驗 SHA。

## 仍未解決（不可解除 STOP_REVIEW_REQUIRED）

股利決議 ≠ 可買賣交易時點的除息日／除權日、真正持股權益認定日、股利支付入帳日；事後查到歷史「董事會日期」不代表資料當時已可見、且當時的擬議內容未必與最終現金／股數一致。此來源只包含 2025 和 2026 股利年度，沒有上市／上櫃 2006–2026 完整現金、股票、增資、減資、合併和股利付款／退還款資料。必須與個別時點的 TWSE #89748／TPEx #11633／#11634、實際公司行動 ex/record/pay 情報和歷史普通股 issuer-day 身分驗證後，才可在用戶 V1.2 的初始結構風險 `R0=實際進場價−初始結構停損價` 動態持有回測中計算全成本與實際權益現金 `realized_net_R`。取得日期本身亦不等於有 500 根有效歷史日 K 暖機；正式全市場逐日 OHLCV 歷史回補付費方案與合法保留權仍是最大 P0 缺口。

完全不更動正式掃描器、`.github/workflows/stock_scanner_integrated.yml`、LINE、Kronos、Fugle 秘鑰、原有每日 P0／每小時監控／雙小時報告，沒有付費、下單或重複呼叫官方股利資料 API。
