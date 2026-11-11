# Licensed current-company identity snapshots: TWSE and TPEx (not historic PIT)

## Official specifically licensed sources

| Market | data.gov.tw dataset | Precisely listed CSV | Fields used |
| --- | --- | --- | --- |
| **TWSE** | [上市公司基本資料 #18419](https://data.gov.tw/dataset/18419) | `https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv` | 公司代號, 公司名稱, 營利事業統一編號, 上市日期 |
| **TPEx** | [上櫃公司基本資料 #25036](https://data.gov.tw/dataset/25036) | `https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv` | 公司代號, 公司名稱, 營利事業統一編號, 上櫃日期 |

Each government portal dataset explicitly names its **政府資料開放授權條款－第1版**. Both downloads are **snapshot resources**. The resource-specific license does **not** authorize the separately restricted TPEx website `/www/zh-tw/company/deListed` endpoint. Keep its prior 43-row evidence read-only and do **not** automatically download the remaining 583 historical terminated listings.

## Research-only acceptance workflow

- Existing TPEx run [#43118031373](https://github.com/jaychung0517/Line-Bot/actions/runs/43118031373) observed 897 current TPEx issuer rows with zero invalid company codes/names, missing registration IDs or invalid OTC dates. [Source artifact #13899472152](https://github.com/jaychung0517/Line-Bot/actions/runs/43118031373/artifacts/13899472152).
- New TWSE workflow `.github/workflows/tw_volume_twse_ogd_issuer.yml` fetches **exactly one** CSV with 20s timeout, 6 MiB size cap, at most five retries on transient errors including 522, **no** retry on 400/401/403/404/525, and rejects changed HTTPS redirects. It captures unmodified source bytes, retrieval timestamp, SHA256, encoding, exact expected headers and missingness counts. Only minimal company code/name/registration ID/observed listing date are normalized; other company contact fields are not copied into the normalized identity table.
- The independent gate re-parses the source, compares normalized rows byte-for-byte and checks both SHA256 and sizes; observed valid source still returns `STOP_REVIEW_REQUIRED` because today’s members cannot reconstruct a historical sample or PIT availability. Partial/error manifests are preserved; `STOP_ERROR` means a genuine schema/integrity/connection problem.
- The GitHub artifact is **14-day temporary evidence**, **not** a durable backup, independent trust anchor or historical time series.
- Dates `上市日期` and `上櫃日期` are *retrospectively observed*. Their presence does not establish that a historic algorithm had known the issuer, security type, identifier or listing status at a past signal time.
- A four-digit ticker is not a permanent company ID. A reliable join must handle company registration identity, issuer changes, TWSE↔TPEx transfers, delisting, relisting, common-stock vs other securities and event-publication timestamps. A registration-ID match is an *identity clue* that still requires dated, independently verifiable evidence of the relevant interval.
- **Next research task**: read the two existing **licensed** snapshot artifacts plus the official TWSE termination list to produce independently SHA-verified code/registration-ID overlap candidates with no new API requests; analyze ambiguous same-code/different-ID collisions and dated listing transitions. Do not claim a full 2006–2026 stock universe or performance before independent historical listing interval, official trading sessions, price/calendar/corporate actions, and data use rights gates pass.

No production scanner, LINE, Kronos, broker credentials, or live trading functions are modified.
