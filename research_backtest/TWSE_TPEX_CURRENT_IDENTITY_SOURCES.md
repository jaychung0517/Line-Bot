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

## 2026-11-12 actual dual current-snapshot status and offline join

The TWSE source-specific [run #43123111678](https://github.com/jaychung0517/Line-Bot/actions/runs/43123111678)
retrieved **1,099 current TWSE issuer rows**, with zero missing
registration IDs, invalid codes/names or invalid observed listing dates,
following one transient retry. It passed **284 offline research tests**.
[Source artifact #13901438662](https://github.com/jaychung0517/Line-Bot/actions/runs/43123111678/artifacts/13901438662).
Together with 897 TPEx issuer rows, this yields **1,996 distinct
market-scoped source rows before cross-market reconciliation**,
not a count of unique all-time issuers.

The next fully offline, **artifact-only** workflow
`.github/workflows/tw_volume_dual_market_identity.yml`
reads these two already archived *specifically licensed*
government-company-snapshot datasets, verifies each original input's
independent source/normalized SHA256 and schema, and compares:

1. Same 4–6 digit stock code across TWSE and TPEx **today**.
2. Same 8-digit company registration ID across market snapshots, even
   if stock codes differ.
3. Within-market multiple codes for one registration ID, marked as an
   ambiguity requiring independent identity/lifecycle evidence.

The output stores review candidates with both source codes/names,
registration IDs and **observed** listing dates. A match is only a
**current snapshot identity clue**: it does NOT prove board transfer,
simultaneous tradability, a valid 2006–2026 point-in-time universe,
historical delisting coverage or trading profits.

All market-history/security-identity/corporate-action/PIT gates remain
`NOT_VERIFIED`; successful replay returns `STOP_REVIEW_REQUIRED`
with reproducible raw/checkpoint evidence. This workflow does **not**
request market data or previously restricted TPEx website endpoints.
Older artifacts expire at their original 14-day deadline; it must not
replace a missing artifact with a silently fetched new data version.

## Registration ID sentinel correction found by source replay

Source replay of the actual 1,099-row TWSE [snapshot #43123111678](https://github.com/jaychung0517/Line-Bot/actions/runs/43123111678)
and [dual-market comparison #43123782997](https://github.com/jaychung0517/Line-Bot/actions/runs/43123782997)
found one **false within-market registration-ID collision**: **eight distinct
listed securities carry `營利事業統一編號=00000000`**. The original schema
accepted any eight decimal digits, incorrectly counting these zeros as
valid IDs and reporting zero missing IDs. This is a placeholder,
**not** a reusable company identity for issuer linkage.

Research source normalization must convert exactly `00000000` to a
missing registration ID (`""`) and increment the **missing-ID** counter
for each affected row. This change is source-specific and audited in
both licensed TWSE and TPEx snapshot parsers, with synthetic regression
tests. The correct original TWSE observed data has **eight
placeholder registration IDs**, not zero registration-ID problems;
the prior one ambiguous-registry-ID group is an artifact of this
placeholder, **not** evidence of the same issuer across codes.

Any new comparison of two source artifacts must use **new normalized
runs produced after this correction**, and pin those source Run IDs.
Old runs remain valid evidence of what was received, but their
normalized corporate-registration join is no longer approved.
Do not silently substitute or rewrite old immutable GitHub Artifacts.
Historical PIT membership and market transfers remain NOT_VERIFIED.

## Correction actually verified and superseding artifact IDs

[PR #34](https://github.com/jaychung0517/Line-Bot/pull/34)
fixed the `00000000` registration sentinel in both specifically licensed
current-company source normalizers; 296 offline research tests passed.

- **TWSE corrected source run
  [#43124449227](https://github.com/jaychung0517/Line-Bot/actions/runs/43124449227)**
  is **1,099 companies**, 8 explicitly missing registration IDs, 0 bad
  codes/names or listing dates. SHA-verified corrected
  [artifact #13902486056](https://github.com/jaychung0517/Line-Bot/actions/runs/43124449227/artifacts/13902486056).
- **TPEx corrected source run
  [#43124449233](https://github.com/jaychung0517/Line-Bot/actions/runs/43124449233)**
  remains **897 companies**, 0 placeholders/missing IDs and the same
  source-specific OGD #25036 restriction.
- Both source jobs intentionally return exit 3 / `STOP_REVIEW_REQUIRED`
  with `errors=[]`. They do **not** claim complete historical or PIT
  market membership.

The next dual-market audit must download only these **two corrected**
source artifacts. It will explicitly report missing registration ID
counts and reject old source normalized artifacts which no longer
match the strengthened parser. Matching code or registration ID across
present-day snapshots still cannot prove a historical transfer.
