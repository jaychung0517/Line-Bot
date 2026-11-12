# Two legal registration change cases, historical name PIT and Innovation Board order eligibility

Reviewed 2026-11-12. Offline-only, exactly 2 manually sourced government
registration claims from public MOEA pages. No private browsing, TPEx
restricted endpoint, new market data download, or raw MOEA page archiving.
The previous OGD-licensed TWSE run 43151992363 source candidates are replayed
by explicit SHA256. Results are two case-review rows, NOT issuer identity history.

**2432**: TWSE old listing termination 倚天資訊 2008-09-01; new TWSE
listing 倚天酷碁-創 2023-05-31. MOEA current company registration ID
22089345 records a registered company-name change 2021-06-03 from
倚天資訊股份有限公司 to 倚天酷碁股份有限公司:
https://findbiz.nat.gov.tw/fts/company/22089345
This contradicts an inference that changed abbreviations necessarily mean
unrelated legal entities. Nonetheless two **separate venue episodes**
must not be price-continuously concatenated through an unverified 15-year gap.
TWSE 2023-05-30 notice names 2432 ordinary shares on Innovation Board and
states qualified-investor restriction at initial listing:
https://investoredu.twse.com.tw/Mobile_Pages/../FileSystem/FileUpload/5bfed58e-4e75-43f1-84ef-e82a286d42ec.pdf

**8497**: old 2020-10-30 terminated listing 格威傳媒; source retrospective
listing date 2018-03-23, but recent-listing snapshot uses name 聯廣. MOEA
registration ID 11330555 dates name change 格威傳媒股份有限公司 to
聯廣廣告股份有限公司 **2022-05-17**, after the 2020 exit:
https://findbiz.nat.gov.tw/fts/company/11330555
Thus a TODAY-normalized company name appearing alongside a historic event is
NOT a historically available company name. Tag as an ex-post future-name leak.

**Board rule**: TWSE official 2024-12-17 notice says Innovation Board stops
requiring qualified-investor status **2025-01-06**, but nonprofessional
investors still require signed risk notification before first buy.
https://www.twse.com.tw/staticFiles/news/news/tsecnews/8a8216d693d24db20193d3704ed30005.pdf
For ordinary retail before this date, qualified investor prerequisite
fails; after it, board-only requirement may pass if risk notice signed.
Neither outcome authorizes a full simulated fill without identity, session,
volume, corporate action and market eligibility verification.

Both MOEA source claims were **manually verified from public official pages**;
the workflow does NOT archive or independently fetch the underlying
government page HTML; future reviewers must revisit source URLs and confirm
any changed history. No verified PIT/issuer membership or portfolio PnL.
Other 92 code overlaps remain unreviewed. Safe source replay exits
STOP_REVIEW_REQUIRED (3); failed provenance/CSV exits STOP_ERROR (2).
