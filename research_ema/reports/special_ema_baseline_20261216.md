# Yang Yun-Hsiang special EMA long/short swing｜daily baseline backtest report

> Design: `docs/superpowers/specs/2026-12-16-special-ema-baseline-design.md`; code: `research_ema/`.
> Special EMA23 (K=1/23, same as standard EMA45), ±1%/±3% filter, hold/swing legs 50/50, swing leg +10% trailing stop and re-entry; close-confirmed, filled at next-day open; costs deducted. Daily version only; the course's 30-minute version is not verified.

## 1. Conclusion

- **Individual stocks (both ways, fixed 30% giveback, main cost): not effective.** Average per trade -0.12% in 2016–21 and -0.23% in 2022–26; 8% of liquid stocks beat their own buy-and-hold on MAR (need > 50%).
- **Index (TX both ways, fixed 30% giveback, main cost): not effective.** Average per trade 1.16% in 2000–12 and 1.15% in 2013–26; MAR 0.138 vs buy-and-hold 0050 0.149.
- Other versions passing both criteria — stocks: none; index: TX futures｜long only｜fixed 30% giveback｜main cost; TX futures｜long only｜fixed 30% giveback｜conservative cost; TX futures｜long only｜stepped｜main cost; TX futures｜long only｜stepped｜conservative cost; 0050｜long only｜fixed 30% giveback｜main cost; 0050｜long only｜fixed 30% giveback｜conservative cost; 0050｜long only｜stepped｜main cost; 0050｜long only｜stepped｜conservative cost.
- Pass/fail for every version (long only, short only, stepped tightening, conservative cost, 0050) is in the verdict tables in §2.1 and §3.1.

## 2. Individual stocks

- Stocks: 2,068 with ≥70 tradable bars; 419 counted in "beats buy-and-hold" (≥250 bars after warmup, and ≥50% of evaluation days meet the 1,000-lot average-volume threshold).
- Trades: 589,514 (each opening and closing of each leg counts as one, all versions combined).

### 2.1 Verdict (criteria fixed before running)

(a) Average net return per trade > 0 in both 2016–2021 and 2022–2026; (b) more than half of liquid stocks have annualized return ÷ max drawdown (MAR) above their own buy-and-hold.

| version | 2016–21 avg per trade% | 2022–26 avg per trade% | (a) | share of liquid stocks beating B&H% | share of all stocks% | (b) | effective |
|---|---:|---:|---:|---:|---:|---:|---:|
| both ways｜fixed 30% giveback｜main cost | -0.12 | -0.23 | ✗ | 8.35 | 16.92 | ✗ | ✗ |
| both ways｜fixed 30% giveback｜conservative cost | -0.78 | -0.87 | ✗ | 4.53 | 14.56 | ✗ | ✗ |
| both ways｜stepped｜main cost | -0.11 | -0.21 | ✗ | 8.83 | 17.07 | ✗ | ✗ |
| both ways｜stepped｜conservative cost | -0.78 | -0.86 | ✗ | 4.77 | 14.60 | ✗ | ✗ |
| long only｜fixed 30% giveback｜main cost | 1.46 | 0.83 | ✓ | 16.71 | 16.20 | ✗ | ✗ |
| long only｜fixed 30% giveback｜conservative cost | 0.80 | 0.18 | ✓ | 8.83 | 13.39 | ✗ | ✗ |
| long only｜stepped｜main cost | 1.44 | 0.82 | ✓ | 17.90 | 16.54 | ✗ | ✗ |
| long only｜stepped｜conservative cost | 0.78 | 0.17 | ✓ | 9.55 | 13.59 | ✗ | ✗ |

### 2.2 Per-stock account distribution (liquid stocks, main cost)

| version | median annualized% | annualized 25th% | annualized 75th% | median max drawdown% | median MAR | median time in market% |
|---|---:|---:|---:|---:|---:|---:|
| both ways｜fixed 30% giveback｜main cost | -3.75 | -9.39 | 2.27 | -67.49 | -0.05 | 85.84 |
| both ways｜stepped｜main cost | -3.36 | -8.98 | 2.55 | -66.80 | -0.05 | 85.84 |
| long only｜fixed 30% giveback｜main cost | 3.89 | -1.50 | 8.93 | -47.04 | 0.08 | 43.01 |
| long only｜stepped｜main cost | 3.90 | -1.40 | 8.90 | -47.06 | 0.08 | 43.01 |
| buy-and-hold | 13.73 | 5.64 | 21.90 | -62.02 | 0.24 | 100.00 |

### 2.3 Per-trade stats: both ways｜fixed 30% giveback｜main cost (all stocks)

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | short | 22564 | 27.21 | -2.20 | -4.28 | 1.51 | 0.56 | 28.72 |
| hold leg | first entry | long | 21180 | 28.03 | 2.21 | -4.09 | 3.85 | 1.50 | 29.78 |
| swing leg | first entry | short | 22564 | 39.60 | -0.68 | -3.35 | 1.29 | 0.84 | 15.86 |
| swing leg | first entry | long | 21180 | 40.90 | 0.33 | -3.22 | 1.57 | 1.09 | 14.84 |
| swing leg | re-entry | short | 4448 | 35.90 | -1.67 | -4.52 | 1.21 | 0.68 | 15.16 |
| swing leg | re-entry | long | 6533 | 41.65 | 0.19 | -3.62 | 1.46 | 1.05 | 12.48 |
| all |  |  | 98469 | 34.52 | -0.17 | -3.79 | 1.82 | 0.96 | 21.33 |

### 2.3 Per-trade stats: long only｜fixed 30% giveback｜main cost (all stocks)

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | long | 21180 | 28.03 | 2.21 | -4.09 | 3.85 | 1.50 | 29.78 |
| swing leg | first entry | long | 21180 | 40.90 | 0.33 | -3.22 | 1.57 | 1.09 | 14.84 |
| swing leg | re-entry | long | 6533 | 41.65 | 0.19 | -3.62 | 1.46 | 1.05 | 12.48 |
| all |  |  | 48893 | 35.42 | 1.13 | -3.70 | 2.32 | 1.27 | 21.00 |

### 2.4 Yearly average return (equal-weighted average of liquid stocks' accounts, main cost)

| year | both ways% | long only% | buy-and-hold% |
|---|---:|---:|---:|
| 2016 | -0.31 | 2.85 | 11.90 |
| 2017 | 5.29 | 14.01 | 38.50 |
| 2018 | -1.88 | -3.46 | -8.68 |
| 2019 | -1.54 | 7.97 | 30.54 |
| 2020 | 8.53 | 14.92 | 38.25 |
| 2021 | -0.86 | 12.98 | 41.51 |
| 2022 | -3.26 | -7.78 | -15.57 |
| 2023 | 2.02 | 14.39 | 45.79 |
| 2024 | -3.70 | 1.91 | 14.57 |
| 2025 | 2.68 | 7.65 | 19.90 |
| 2026 | -0.76 | 11.68 | 33.88 |

## 3. Index (2000-01-04 to 2026-12-15)

### 3.1 Verdict (criteria fixed before running)

(a) Average net return per trade > 0 in both 2000–2012 and 2013–2026; (b) full-period MAR above buy-and-hold 0050.

| version | 2000–12 avg per trade% | 2013–26 avg per trade% | (a) | MAR | B&H 0050 MAR | (b) | effective |
|---|---:|---:|---:|---:|---:|---:|---:|
| TX futures｜both ways｜fixed 30% giveback｜main cost | 1.156 | 1.150 | ✓ | 0.138 | 0.149 | ✗ | ✗ |
| TX futures｜both ways｜fixed 30% giveback｜conservative cost | 1.086 | 1.073 | ✓ | 0.118 | 0.149 | ✗ | ✗ |
| TX futures｜both ways｜stepped｜main cost | 1.189 | 1.181 | ✓ | 0.144 | 0.149 | ✗ | ✗ |
| TX futures｜both ways｜stepped｜conservative cost | 1.119 | 1.104 | ✓ | 0.124 | 0.149 | ✗ | ✗ |
| TX futures｜long only｜fixed 30% giveback｜main cost | 2.250 | 3.208 | ✓ | 0.403 | 0.149 | ✓ | ✓ |
| TX futures｜long only｜fixed 30% giveback｜conservative cost | 2.172 | 3.111 | ✓ | 0.384 | 0.149 | ✓ | ✓ |
| TX futures｜long only｜stepped｜main cost | 2.266 | 3.257 | ✓ | 0.408 | 0.149 | ✓ | ✓ |
| TX futures｜long only｜stepped｜conservative cost | 2.188 | 3.160 | ✓ | 0.390 | 0.149 | ✓ | ✓ |
| TX futures｜short only｜fixed 30% giveback｜main cost | 0.085 | -0.953 | ✗ | -0.023 | 0.149 | ✗ | ✗ |
| TX futures｜short only｜fixed 30% giveback｜conservative cost | 0.023 | -1.009 | ✗ | -0.026 | 0.149 | ✗ | ✗ |
| TX futures｜short only｜stepped｜main cost | 0.136 | -0.941 | ✗ | -0.022 | 0.149 | ✗ | ✗ |
| TX futures｜short only｜stepped｜conservative cost | 0.073 | -0.996 | ✗ | -0.024 | 0.149 | ✗ | ✗ |
| 0050｜long only｜fixed 30% giveback｜main cost | 1.143 | 4.072 | ✓ | 0.329 | 0.149 | ✓ | ✓ |
| 0050｜long only｜fixed 30% giveback｜conservative cost | 0.775 | 3.696 | ✓ | 0.257 | 0.149 | ✓ | ✓ |
| 0050｜long only｜stepped｜main cost | 1.153 | 4.026 | ✓ | 0.327 | 0.149 | ✓ | ✓ |
| 0050｜long only｜stepped｜conservative cost | 0.785 | 3.650 | ✓ | 0.255 | 0.149 | ✓ | ✓ |

### 3.2 Curves (main cost and benchmarks)

| version | annualized% | max drawdown% | MAR | worst year% | time in market% | growth multiple | 2000–02 ann.% | 2003–09 ann.% | 2010–19 ann.% | 2020–26 ann.% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TX futures｜both ways｜fixed 30% giveback｜main cost | 5.88 | -42.49 | 0.14 | -25.82 | 99.28 | 4.67 | 23.41 | 3.69 | -4.03 | 16.59 |
| TX futures｜both ways｜stepped｜main cost | 6.08 | -42.13 | 0.14 | -25.81 | 99.28 | 4.91 | 24.01 | 3.83 | -3.97 | 16.94 |
| TX futures｜long only｜fixed 30% giveback｜main cost | 9.03 | -22.41 | 0.40 | -15.04 | 60.63 | 10.28 | 4.07 | 11.76 | 3.44 | 17.03 |
| TX futures｜long only｜stepped｜main cost | 9.11 | -22.35 | 0.41 | -15.04 | 60.63 | 10.48 | 4.07 | 11.84 | 3.45 | 17.26 |
| TX futures｜short only｜fixed 30% giveback｜main cost | -1.69 | -72.55 | -0.02 | -21.99 | 38.65 | 0.63 | 19.97 | -6.27 | -6.32 | 1.44 |
| TX futures｜short only｜stepped｜main cost | -1.58 | -72.23 | -0.02 | -22.00 | 38.65 | 0.65 | 20.63 | -6.20 | -6.27 | 1.51 |
| 0050｜long only｜fixed 30% giveback｜main cost | 8.13 | -24.75 | 0.33 | -14.86 | 60.63 | 8.22 | 1.33 | 6.41 | 3.10 | 21.03 |
| 0050｜long only｜stepped｜main cost | 8.09 | -24.75 | 0.33 | -14.86 | 60.63 | 8.14 | 1.33 | 6.43 | 3.12 | 20.78 |
| Buy-and-hold 0050 | 9.64 | -64.60 | 0.15 | -43.75 | — | 11.93 | -17.57 | 11.31 | 8.85 | 23.36 |
| B trend filter (earlier study) | 10.31 | -27.76 | 0.37 | -11.05 | — | 14.06 | 7.08 | 9.00 | 3.70 | 23.58 |
| Cash 1% | 0.99 | 0.00 | — | 0.92 | — | 1.30 | 1.01 | 0.99 | 0.98 | 0.97 |

### 3.3 After the course (2022-01-03 onward, not part of the verdict)

| version | annualized% | max drawdown% | MAR |
|---|---:|---:|---:|
| TX futures｜both ways｜fixed 30% giveback｜main cost | 20.51 | -23.95 | 0.86 |
| TX futures｜both ways｜stepped｜main cost | 20.86 | -23.80 | 0.88 |
| TX futures｜long only｜fixed 30% giveback｜main cost | 17.19 | -18.04 | 0.95 |
| TX futures｜long only｜stepped｜main cost | 17.34 | -17.81 | 0.97 |
| TX futures｜short only｜fixed 30% giveback｜main cost | 4.77 | -20.35 | 0.23 |
| TX futures｜short only｜stepped｜main cost | 4.85 | -20.17 | 0.24 |
| 0050｜long only｜fixed 30% giveback｜main cost | 21.47 | -16.84 | 1.27 |
| 0050｜long only｜stepped｜main cost | 20.63 | -16.68 | 1.24 |
| Buy-and-hold 0050 | 22.02 | -33.96 | 0.65 |
| B trend filter (earlier study) | 23.28 | -23.07 | 1.01 |
| Cash 1% | 0.97 | 0.00 | — |

### 3.4 Yearly returns (%)

| year | TX both ways | TX long only | TX short only | 0050 long only | Buy-and-hold 0050 | B filter |
|---|---:|---:|---:|---:|---:|---:|
| 2000 | -1.2 | -12.5 | 14.2 | -11.7 | -43.7 | -3.1 |
| 2001 | 38.7 | 20.0 | 16.8 | 13.3 | 20.6 | 22.6 |
| 2002 | 37.1 | 7.4 | 29.4 | 4.0 | -17.4 | 3.3 |
| 2003 | 2.3 | 19.4 | -13.5 | 13.6 | 37.5 | 15.4 |
| 2004 | -17.2 | -1.8 | -14.9 | -9.1 | 5.6 | -2.5 |
| 2005 | 10.3 | 10.4 | 0.9 | 3.1 | 10.0 | -5.2 |
| 2006 | 7.9 | 18.0 | -7.8 | 13.0 | 21.1 | 12.3 |
| 2007 | -8.3 | 1.0 | -8.2 | 5.2 | 10.3 | 0.9 |
| 2008 | 26.3 | -1.7 | 29.6 | -6.9 | -43.3 | -10.6 |
| 2009 | 10.3 | 43.5 | -22.0 | 31.2 | 75.0 | 69.2 |
| 2010 | -12.9 | 2.5 | -14.3 | 3.4 | 13.1 | 7.6 |
| 2011 | -5.8 | -9.5 | 5.0 | -10.5 | -15.8 | -6.9 |
| 2012 | 3.4 | 10.8 | -5.8 | 7.9 | 11.9 | 2.9 |
| 2013 | -11.5 | 4.1 | -14.2 | -2.8 | 11.7 | -0.1 |
| 2014 | -2.0 | 4.5 | -5.3 | 4.1 | 16.7 | 1.6 |
| 2015 | 6.7 | -1.1 | 9.1 | 2.3 | -6.3 | -1.9 |
| 2016 | 6.3 | 14.0 | -5.8 | 13.9 | 19.7 | 10.8 |
| 2017 | 2.5 | 11.0 | -6.7 | 10.4 | 18.1 | 16.3 |
| 2018 | -25.8 | -15.0 | -11.8 | -14.9 | -4.9 | -8.5 |
| 2019 | 4.5 | 18.0 | -10.6 | 22.6 | 33.5 | 19.0 |
| 2020 | 21.7 | 23.3 | 0.8 | 33.9 | 31.1 | 42.2 |
| 2021 | -5.4 | 10.1 | -13.0 | 6.9 | 21.9 | 8.2 |
| 2022 | 8.1 | -6.3 | 17.7 | -8.1 | -21.4 | -11.0 |
| 2023 | -1.0 | 13.6 | -12.1 | 10.8 | 27.5 | 21.9 |
| 2024 | 8.0 | 15.5 | -5.0 | 24.7 | 48.6 | 25.6 |
| 2025 | 42.3 | 32.0 | 10.2 | 38.4 | 36.9 | 41.9 |
| 2026 | 53.6 | 35.6 | 16.3 | 49.8 | 32.0 | 46.6 |

### 3.5 Per-trade stats: TX futures｜both ways｜fixed 30% giveback｜main cost

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | short | 86 | 22.09 | -0.70 | -2.80 | 2.76 | 0.78 | 29.91 |
| hold leg | first entry | long | 85 | 44.71 | 3.45 | -0.47 | 4.01 | 3.25 | 47.49 |
| swing leg | first entry | short | 86 | 23.26 | -1.07 | -2.80 | 2.19 | 0.66 | 19.69 |
| swing leg | first entry | long | 85 | 47.06 | 2.40 | -0.32 | 2.96 | 2.63 | 36.44 |
| swing leg | re-entry | short | 15 | 66.67 | 4.85 | 7.16 | 2.30 | 4.60 | 18.47 |
| swing leg | re-entry | long | 17 | 35.29 | 0.80 | -1.97 | 2.28 | 1.24 | 24.41 |
| all |  |  | 374 | 35.56 | 1.15 | -1.75 | 2.70 | 1.49 | 32.33 |

### 3.5 Per-trade stats: TX futures｜long only｜fixed 30% giveback｜main cost

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | long | 85 | 44.71 | 3.45 | -0.47 | 4.01 | 3.25 | 47.49 |
| swing leg | first entry | long | 85 | 47.06 | 2.40 | -0.32 | 2.96 | 2.63 | 36.44 |
| swing leg | re-entry | long | 17 | 35.29 | 0.80 | -1.97 | 2.28 | 1.24 | 24.41 |
| all |  |  | 187 | 44.92 | 2.73 | -0.59 | 3.24 | 2.64 | 40.37 |

### 3.5 Per-trade stats: TX futures｜short only｜fixed 30% giveback｜main cost

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | short | 86 | 22.09 | -0.70 | -2.80 | 2.76 | 0.78 | 29.91 |
| swing leg | first entry | short | 86 | 23.26 | -1.07 | -2.80 | 2.19 | 0.66 | 19.69 |
| swing leg | re-entry | short | 15 | 66.67 | 4.85 | 7.16 | 2.30 | 4.60 | 18.47 |
| all |  |  | 187 | 26.20 | -0.43 | -2.58 | 2.42 | 0.86 | 24.29 |

### 3.5 Per-trade stats: 0050｜long only｜fixed 30% giveback｜main cost

| leg | type | direction | trades | win rate% | avg% | median% | payoff ratio | profit factor | avg bars held |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hold leg | first entry | long | 85 | 41.18 | 3.27 | -1.14 | 3.90 | 2.73 | 47.49 |
| swing leg | first entry | long | 85 | 42.35 | 2.21 | -1.12 | 3.03 | 2.23 | 37.65 |
| swing leg | re-entry | long | 16 | 37.50 | 1.03 | -1.73 | 2.25 | 1.35 | 24.00 |
| all |  |  | 186 | 41.40 | 2.59 | -1.14 | 3.31 | 2.34 | 40.97 |

## 4. Limitations

- Daily only: the course mainly uses 30-minute bars for stocks and 5-minute bars for the index; this test cannot speak for those versions.
- Survivorship bias: 46 of the 148 common stocks delisted after 2016 have no price data, which makes stock results look somewhat better.
- Short selling assumes stock borrow is always available (with a 0.08% borrow fee), ignoring forced buy-ins and margin-short limits; optimistic.
- Daily bars can't show whether the high or the low came first, so the trailing stop uses the conservative ordering (a day that activates it cannot also stop out that day).
- 0050 before its 2003-06-30 listing is simulated from the index plus an assumed dividend; the B filter executes at T+1 close, unlike this strategy's next-day open.
- Idle cash earns 1% a year; stock and 0050 positions earn no interest; TX equity always earns interest.
