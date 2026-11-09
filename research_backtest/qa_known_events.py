"""Audit known 2317/2603 historical trading halts in the Phase 1 sample.

A 2330 trading-day set is only a sample comparator, NOT the official TWSE calendar.
Any other missing market day must be investigated; do not fill or silently delete it.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import zipfile

REFERENCE = Path(__file__).with_name("known_halts_sample.json")


def flag_days(ticker: str, reference_days: set[str], observed_days: set[str], events: list[dict]) -> dict:
    missing = sorted(reference_days - observed_days)
    expected = []
    unexpected = []
    for day in missing:
        is_halt = any(event["stock_id"] == ticker and event["first_date"] <= day <= event["last_date"] for event in events)
        (expected if is_halt else unexpected).append(day)
    return {"ticker": ticker, "missing": len(missing), "known_halt_dates": expected, "unexplained_dates": unexpected}


def audit_zip(archive_path: Path) -> dict:
    fixture = json.loads(REFERENCE.read_text(encoding="utf-8"))
    with zipfile.ZipFile(archive_path) as z:
        manifest = json.loads(z.read("manifest.json"))
        tickers = {q["stock_id"] for q in manifest["quality"]}
        if not {"2330", "2317", "2603"} <= tickers:
            raise ValueError("Known-event QA requires the three-stock reference sample")
        observed = {}
        for ticker in ("2330", "2317", "2603"):
            with z.open(f"raw/{ticker}.csv") as f:
                observed[ticker] = {row["date"] for row in csv.DictReader(io.TextIOWrapper(f,encoding="utf-8"))}
    results = [flag_days(ticker, observed["2330"], observed[ticker], fixture["events"]) for ticker in ("2317","2603")]
    bad_2317 = next(q for q in manifest["quality"] if q["stock_id"] == "2317")
    zero_price_exceptions = [q for q in bad_2317.get("invalid_examples",[]) if q["date"]=="2025-07-30" and
                             q["open"]==q["high"]==q["low"]==q["close"]==0]
    return {"reference": "2330 traded dates in sample (not official calendar)",
            "events": fixture["events"], "date_classifications": results,
            "2317_suspension_zero_bar_observed": bool(zero_price_exceptions),
            "remaining_unexplained_days": sum(len(x["unexplained_dates"]) for x in results),
            "warnings": ["Only two manually verified halts; not comprehensive corporate-action QA",
                         "Capital reduction share conversions are NOT yet applied to trading PnL"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    result=audit_zip(a.archive)
    if a.output:
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result["remaining_unexplained_days"]:
        raise SystemExit("Unexplained missing sample trading days remain")


if __name__=="__main__":
    main()
