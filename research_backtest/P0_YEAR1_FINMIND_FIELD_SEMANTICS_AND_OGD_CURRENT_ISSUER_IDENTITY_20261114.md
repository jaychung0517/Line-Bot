# P0 YEAR1 — FinMind emerging-field semantics and two OGD-licensed current company identity sources

## Why this is the next valid step

Official [FinMind Taiwan Stock Technical documentation](https://finmind.github.io/tutor/TaiwanMarket/Technical/) explicitly says emerging equities do not have a conventional TWSE/TPEx session opening price. Its `TaiwanStockPrice.open` for emerging shares is the **previous day's average**, which may legitimately be above `max` or below `min`. If there is no formally announced quote, `open,max,min,close` can be zero despite nonzero daily reported activity. These are SOURCE SEMANTICS, not automatic missing-data corruption. Market episodes must be confirmed with **dated official evidence** before an emerging-source item is included in any TWSE/TPEx ordinary-share backtest. Original daily quote data and all flags are preserved.

Original five SHA-verified private FinMind source ZIPs (2023-01-01 to 2026-11-13) plus original 4388-row FinMind stock info source were independently replayed. In research year1 2025-11-13 to 2026-11-13, the exact **483,460** candidate stock-date original quote rows break down:
- **476,745** four-price-positive, consistent high/low and positive volume/amount, but **historic ordinary issuer-day status NOT VERIFIED**;
- **2,071** open-only range exceptions in 70 codes with ex-post emerging source dates, while high/low/close alone are internally valid: consistent with **emerging prior-average open definition**, not quote corruption;
- **117** open-only prior average preserved, high/low/close=0, volume=amount=0, in 16 of the same emerging-history codes: a no-announced-price source pattern;
- **2,794** four prices zero but reported trade activity exists: no announced daily quote, not a usable close;
- **1,733** four prices zero and no activity: no announced daily quote/volume.
Total **6,715** formerly labeled as abnormal source rows are classified by documented source-field semantics. The ex-post FinMind emerging source end date is NOT a legal listing/TPEx transfer effective date and the classifications do not automatically approve any bar for strategy, IPO date or issuer denominator. Do not fill missing close or use emerging prior-average as an exchange opening price.

**Reproducible 2176-code private field-semantics report**: [Drive ZIP](https://drive.google.com/file/d/1JA4ZZEgQj-TWH7KfekmQP0sy_bQZAVsa/view) 15,765 bytes SHA256 `40db6e7d1068408abf58f5330d575d9d0fd23b6898d7feb622f5a75729dbd5aa`, restored into owner private `TW_Stock_Volume_Backtest` folder, independently re-downloaded and ZIP SHA/CRC PASS. Holds summary.json, per-code aggregate flags and byte-for-byte reproducible offline audit script, source ZIP hashes and SHA manifest. **No raw daily OHLCV or user's secrets**.

## Legal corporate issuer identity master — new two-request official OGD one-shot

- [Government Open Data #18419 TWSE listed company basic data](https://data.gov.tw/dataset/18419): monthly current issuer snapshot with company code, legal name, **eight-digit business registration number / UBN**, source date and **TWSE official listed date**. Original CSV source `https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv`. OGD v1 licensed.
- [Government Open Data #25036 TPEx company basic data](https://data.gov.tw/dataset/25036): daily current issuer snapshot with matching UBN and **TPEx official listing date**; original `https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv`. OGD v1 licensed.
- New isolated one-shot [workflow `tw_volume_p0_official_current_company_master.yml`](../.github/workflows/tw_volume_p0_official_current_company_master.yml) makes **exactly two latest official original CSV GETs** when merged to main (and no cron), strictly verifies source SHA/schema/UBN/code/date, stores original privately in GitHub Artifact and, if existing OAuth credentials allow, same owner-private Drive folder; second independent no-network replay job.
- **Important:** Current company master is not full historical 2025–2026 issuer-day census. It may omit historical delisted and transferred issuers; an original UBN and official venue entry date can provide a positive **as-of-current snapshot anchor** for a surviving company, not assume the company was TWSE/TPEX listed every prior date or that it was the same legal identity as a historic same-code source. Official historical transfer/delist events and verified issuer episodes must still be added.

## Formal quality blockers (unchanged)

2,176 FinMind source-code responses are fully acquired, **not 2,176 verified ordinary issuer IDs**. Need all historic official TWSE+TPEx legal ordinary-share issuer-day episodes incl delisted, new IPO and transfers, realistic official trading day calendar, no-trade/halts, prior 500 eligible bars for every potential signal, corporate action/split/dividend entitlements and consistent TPEx day-volume aggregation definition. The existing 853/876 TPEx one-day OGD-vs-FinMind volume comparisons remain a **scope discrepancy**, not proof FinMind is inaccurate; don't yet run 2x volume signals.

Only research scripts/tests/one-shot open-data research workflow modified; no changes to production scanner, LINE, Kronos, broker, GitHub Secrets, FinMind original hourly schedule (already manual recovery), hourly QA monitor or 2h read-only report. Strategy V1.2 `STOP_REVIEW_REQUIRED`.
