"""Audit 2317 and 2603 halt dates using historic three-stock phase-1 data.

Reference 2330 dates are ONLY a sample comparator, not the full TWSE market calendar.
Explicit known halts are backed by the dated company announcements in fixture JSON.
"""
from __future__ import annotations
import argparse
import csv
import io
import json
from pathlib import Path
import zipfile

REFERENCE = Path(__file__).with_name("known_halts_sample.json")
REQUIRED = ("2330", "2317", "2603")


def flag_days(ticker: str, reference_days: set[str], observed_days: set[str], events: list[dict]) -> dict:
    missing = sorted(reference_days - observed_days)
    expected, unexpected = [], []
    for day in missing:
        halted = any(e["stock_id"] == ticker and e["first_date"] <= day <= e["last_date"] for e in events)
        (expected if halted else unexpected).append(day)
    return {"ticker": ticker, "missing": len(missing), "known_halt_dates": expected, "unexplained_dates": unexpected}


def audit_path(source: Path) -> dict:
    fixture = json.loads(REFERENCE.read_text(encoding="utf-8"))
    # Can inspect a GitHub Actions research-output directory OR downloaded ZIP.
    if source.is_dir():
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        observed = {
            ticker: {r["date"] for r in csv.DictReader((source / "raw" / f"{ticker}.csv").open(encoding="utf-8", newline=""))}
            for ticker in REQUIRED
        }
    else:
        with zipfile.ZipFile(source) as z:
            manifest = json.loads(z.read("manifest.json"))
            observed = {}
            for ticker in REQUIRED:
                with z.open(f"raw/{ticker}.csv") as f:
                    observed[ticker] = {r["date"] for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))}
    tickers = {q["stock_id"] for q in manifest["quality"]}
    if not set(REQUIRED) <= tickers:
        raise ValueError("Known halt QA only applies to the three-stock 2330/2317/2603 reference sample")
    results = [flag_days(ticker, observed["2330"], observed[ticker], fixture["events"]) for ticker in ("2317", "2603")]
    bad = next(q for q in manifest["quality"] if q["stock_id"] == "2317")
    invalid_zero_2317 = any(
        q.get("date") == "2025-07-30" and
        all(q.get(k) == 0 for k in ("open", "high", "low", "close"))
        for q in bad.get("invalid_examples", [])
    )
    return {
        "reference": "2330 traded dates in this specific sample (NOT official market calendar)",
        "events": fixture["events"],
        "date_classifications": results,
        "2317_halt_zero_bar_observed_in_source": invalid_zero_2317,
        "remaining_unexplained_days": sum(len(x["unexplained_dates"]) for x in results),
        "warnings": ["Only verified 2022/2025 halts; NOT a complete corporate-action feed",
                     "Capital reduction share conversion and cash refund NOT yet included in PnL"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Phase 1 output directory or downloaded artifact ZIP")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit_path(args.source)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["remaining_unexplained_days"]:
        raise SystemExit("Unexplained missing dates remain in this sample")


if __name__ == "__main__":
    main()
