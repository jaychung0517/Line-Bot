# Historical whole-market price readiness: six-days-only diagnostic

Only two previously saved GitHub Actions Artifacts are used: run 42842506926
(six daily TWSE and TPEx official source JSONs, years 2010/2016/2025)
and run 43146796047 (OGD-1.0-licensed FSC #103533 316 monthly company counts).
Independent source-specific quality checks and pinned original SHA256 detect
substitution or later revisions. This workflow makes NO market requests.

For each one-day market table, distinct syntactically four-digit codes and
basic positive/OHLC-valid/volume-positive rows are counted separately.
FSC counts represent a MONTH, not necessarily that trading day, and may
use different issuer and security-type definitions. Neither difference
nor ratio proves true historical stock coverage or delisting/halts.
The derived report contains six aggregate rows, without TPEx website raw
data or full security-code listings. Its positive recheck deliberately exits
STOP_REVIEW_REQUIRED (3); bad source evidence exits STOP_ERROR (2).

No full-market 2006-2025 trading history, price adjustments, PIT membership,
orders, production scanner/LINE/Kronos modifications or securities advice.
