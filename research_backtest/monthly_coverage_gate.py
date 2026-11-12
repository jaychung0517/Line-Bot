"""Fail-closed monthly historical OHLCV numerator/denominator audit.

Research-only arithmetic. Inputs are explicitly verified counts, NOT ticker
strings or issuer identity evidence. Never upgrades a PIT or trading gate.
"""
from collections import Counter
from datetime import date


def _month(value):
    if not isinstance(value, str) or len(value) != 7 or value[4] != "-":
        raise ValueError("Month must be YYYY-MM")
    y, m = value[:4], value[5:]
    if not (y.isdigit() and m.isdigit() and 1 <= int(m) <= 12):
        raise ValueError("Invalid month")
    return value


def audit_monthly_coverage(denominator, numerator, start="2006-01", end="2025-12"):
    """Return month-by-month *candidate* coverage, never market validation.

    denominator: rows {month, twse_count, tpex_count} from licensed census.
    numerator: rows {month, market, distinct_verified_issuer_count}, generated
    only from independently reviewed licensed daily price archives. Empty
    numerator is NOT zero coverage. A count cannot prove full daily OHLCV.
    """
    _month(start)
    _month(end)
    if start > end:
        raise ValueError("Reverse window")
    d = {}
    for row in denominator:
        m = _month(row["month"])
        if m in d:
            raise ValueError("Duplicate denominator month")
        values = {}
        for market in ("twse", "tpex"):
            v = row.get(market + "_count")
            if v is not None and (type(v) is not int or v < 0):
                raise ValueError("Invalid denominator count")
            values[market] = v
        d[m] = values
    n = {}
    for row in numerator:
        m = _month(row["month"])
        market = row["market"]
        v = row["distinct_verified_issuer_count"]
        if market not in ("twse", "tpex") or type(v) is not int or v < 0:
            raise ValueError("Invalid numerator")
        if (m, market) in n:
            raise ValueError("Duplicate numerator month-market")
        n[(m, market)] = v
    out = []
    year, month = map(int, start.split("-"))
    while f"{year:04d}-{month:02d}" <= end:
        m = f"{year:04d}-{month:02d}"
        for market in ("twse", "tpex"):
            denom = d.get(m, {}).get(market)
            num = n.get((m, market))
            if denom is None:
                status = "DENOMINATOR_NOT_OBSERVED"
            elif num is None:
                status = "NUMERATOR_NOT_VERIFIED"
            elif denom == 0 or num > denom:
                status = "DEFINITION_MISMATCH_REVIEW"
            else:
                status = "CANDIDATE_RATIO_ONLY"
            out.append({"month": m, "market": market, "denominator": denom,
                        "numerator": num, "candidate_ratio": (
                            num / denom if status == "CANDIDATE_RATIO_ONLY" else None),
                        "status": status, "pit_verified": False,
                        "full_daily_ohlcv_verified": False})
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return {"status": "NOT_VERIFIED", "historical_universe_verified": False,
            "backtest_enabled": False, "rows": out,
            "status_counts": dict(Counter(r["status"] for r in out))}
