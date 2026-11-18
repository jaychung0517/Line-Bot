"""Compare frozen fixed-cash equity curves with annual walk-forward selection."""

import argparse
from datetime import date
import json
import math
from pathlib import Path

from research_backtest.v13_fixed_capital_stream_replay import digest


def metrics(start, values):
    peak = start
    drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = max(drawdown, 1 - value / peak)
    return {"pnl_ntd": values[-1] - start, "net_return": values[-1] / start - 1,
            "max_drawdown": drawdown}


def evaluate(curves, initial_cash, first_test_year):
    if not math.isfinite(initial_cash) or initial_cash <= 0 or not curves:
        raise ValueError("Positive initial cash and candidate curves required")
    equities = {}
    calendar = None
    for candidate in curves:
        name = candidate["id"]
        if not name or name in equities:
            raise ValueError("Candidate IDs must be unique")
        rows = candidate["curve"]
        dates = [date.fromisoformat(row["date"]) for row in rows]
        values = [float(row["marked_account_equity"]) for row in rows]
        if (not dates or dates != sorted(set(dates))
                or any(not math.isfinite(v) or v <= 0 for v in values)):
            raise ValueError("Each curve requires increasing dates and positive equity")
        if calendar is not None and dates != calendar:
            raise ValueError("Candidates must share the same daily valuation calendar")
        calendar = dates
        equities[name] = values
    years = sorted({day.year for day in calendar})
    if not years[0] < first_test_year <= years[-1]:
        raise ValueError("An earlier training year and a test year are required")
    folds = []
    for year in years:
        if year < first_test_year:
            continue
        start = next(i for i, day in enumerate(calendar) if day.year == year)
        end = next((i for i, day in enumerate(calendar) if day.year > year), len(calendar))
        training = {name: metrics(initial_cash, values[:start])
                    for name, values in equities.items()}
        winner = min(training, key=lambda name: (-training[name]["net_return"],
                                                  training[name]["max_drawdown"], name))
        values = equities[winner]
        folds.append({"year": year, "candidate": winner, "training": training[winner],
                      "test_start": calendar[start].isoformat(),
                      "test_end": calendar[end - 1].isoformat(),
                      "test_sessions": end - start,
                      "test": metrics(values[start - 1], values[start:end])})
    return {"status": "EXPLORATORY", "formal_result": False,
            "test_unit": "candidate equity segment including carry-in positions",
            "fees_and_taxes": "inherited from supplied equity curves",
            "candidate_count": len(equities), "folds": folds,
            "positive_test_folds": sum(fold["test"]["net_return"] > 0 for fold in folds)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--curves", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--initial-cash", type=float, required=True)
    parser.add_argument("--first-test-year", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if digest(args.curves) != args.sha256:
        parser.error("Equity source SHA256 mismatch")
    result = evaluate(json.loads(args.curves.read_bytes()), args.initial_cash,
                      args.first_test_year)
    result["equity_source_sha256"] = args.sha256
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
