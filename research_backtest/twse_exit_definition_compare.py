"""Replay two prior artifacts. Ex-post TWSE records != FSC company aggregates."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from research_backtest.fsc_ogd103534_twse_annual import parse as parse_fsc
from research_backtest.fsc_ogd103534_twse_annual_gate import evaluate as fsc_gate
from research_backtest.twse_delisted_probe import parse_html
from research_backtest.twse_delisted_gate import evaluate as twse_gate

SHAS = ("f8be1adf48caf2ce550dec26b9f6112718efd7dc6a921cad3406a3585305ff15",
        "3ba1395a7549d8ebee35c02350bb5470c9cdde68ddc4339a461b6d19953a9228")
YEARS = ("year", "fsc_exit_count", "twse_records", "twse_four_digit",
         "twse_other_length", "raw_minus_fsc", "four_digit_minus_fsc",
         "comparable_verified")
DETAIL = ("year", "day", "stock_code", "company_name", "code_length",
          "ordinary_share_verified", "pit_verified")
FLAGS = ("issuer_history_verified", "common_share_verified", "pit_verified",
         "definitions_comparable", "full_backtest_enabled")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rebuild(fsc: Path, twse: Path, expected=SHAS):
    for d in (fsc, twse):
        if not d.is_dir() or d.is_symlink() or (d / "manifest.json").is_symlink():
            raise ValueError("Source directory/manifest is absent or symlinked")
    fm = json.loads((fsc / "manifest.json").read_text(encoding="utf-8"))
    tm = json.loads((twse / "manifest.json").read_text(encoding="utf-8"))
    fg, tg = fsc_gate(fm, fsc), twse_gate(tm, twse)
    if any(v["status"] != "STOP_REVIEW_REQUIRED" or v["errors"] for v in (fg, tg)):
        raise ValueError("Prior source gate did not authenticate data")
    original = (fsc / "original.csv", twse / "raw_twse_delist.html")
    if any(p.is_symlink() for p in original):
        raise ValueError("Symlink source")
    fraw, traw = (p.read_bytes() for p in original)
    if (digest(fraw), digest(traw)) != tuple(expected):
        raise ValueError("Source original differs from pinned SHA256 evidence")
    annual = parse_fsc(fraw)["rows"]
    events = parse_html(traw)
    observed = {row["year"]: row["terminated_count"] for row in annual}
    if not observed or len(observed) != len(annual):
        raise ValueError("Missing/duplicate annual source years")
    all_count = Counter(int(e["delisted_date"][:4]) for e in events)
    four_count = Counter(int(e["delisted_date"][:4]) for e in events
                         if len(e["stock_id"]) == 4)
    yearly = []
    for y, n in sorted(observed.items()):
        yearly.append({
            "year": y, "fsc_exit_count": n,
            "twse_records": all_count[y], "twse_four_digit": four_count[y],
            "twse_other_length": all_count[y] - four_count[y],
            "raw_minus_fsc": None if n is None else all_count[y] - n,
            "four_digit_minus_fsc": None if n is None else four_count[y] - n,
            "comparable_verified": "False",
        })
    detail = sorted(({
        "year": int(e["delisted_date"][:4]), "day": e["delisted_date"],
        "stock_code": e["stock_id"], "company_name": e["company_name"],
        "code_length": len(e["stock_id"]), "ordinary_share_verified": "False",
        "pit_verified": "False",
    } for e in events if int(e["delisted_date"][:4]) in observed),
        key=lambda e: (e["day"], e["stock_code"]))
    result = {
        "schema_version": 1, "status": "EX_POST_DEFINITION_REVIEW_ONLY",
        "source_run_ids": {"FSC": 43139754730, "TWSE": 43011367739},
        "source_hashes": {"FSC": digest(fraw), "TWSE": digest(traw)},
        "observed_years": len(yearly), "first_year": min(observed),
        "last_year": max(observed), "fsc_known_exits":
            sum(n for n in observed.values() if n is not None),
        "twse_ex_post_records": len(detail),
        "four_digit_records": sum(e["twse_four_digit"] for e in yearly),
        "other_length_records": sum(e["twse_other_length"] for e in yearly),
        "raw_mismatch_years": [e["year"] for e in yearly
                               if e["raw_minus_fsc"] not in (0, None)],
        "four_digit_mismatch_years": [e["year"] for e in yearly
                                      if e["four_digit_minus_fsc"] not in (0, None)],
        "twse_records_outside_fsc_years": len(events) - len(detail),
        **{k: False for k in FLAGS},
    }
    return result, yearly, detail


def make_csv(rows, fields):
    from io import StringIO
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def generate(fsc: Path, twse: Path, out: Path, expected=SHAS):
    out.mkdir(parents=True, exist_ok=False)
    try:
        m, years, detail = rebuild(fsc, twse, expected)
        for name, rows, fields in (("yearly.csv", years, YEARS),
                                   ("review.csv", detail, DETAIL)):
            raw = make_csv(rows, fields)
            (out / name).write_bytes(raw)
            m[name + "_sha256"] = digest(raw)
            m[name + "_bytes"] = len(raw)
    except (OSError, ValueError, KeyError, TypeError) as e:
        m = {"schema_version": 1, "status": "STOP_ERROR",
             "reason": str(e)[:200], **{k: False for k in FLAGS}}
    (out / "manifest.json").write_text(json.dumps(
        m, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return m


def verify(fsc: Path, twse: Path, out: Path, expected=SHAS):
    errors = []
    try:
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        recomputed, years, detail = rebuild(fsc, twse, expected)
        if m.get("status") != "EX_POST_DEFINITION_REVIEW_ONLY":
            errors.append("Bad report status")
        for k in FLAGS:
            if m.get(k) is not False:
                errors.append("Unsupported historical/PIT claim: " + k)
        for k, v in recomputed.items():
            if m.get(k) != v:
                errors.append("Independent metadata replay mismatch: " + k)
        for name, rows, fields in (("yearly.csv", years, YEARS),
                                   ("review.csv", detail, DETAIL)):
            path = out / name
            if path.is_symlink() or not path.is_file():
                errors.append("Missing or symlinked report: " + name)
                continue
            raw = path.read_bytes()
            if (raw != make_csv(rows, fields) or m.get(name + "_sha256") != digest(raw)
                    or m.get(name + "_bytes") != len(raw)):
                errors.append("Nonreproducible output: " + name)
    except (OSError, ValueError, TypeError, KeyError):
        errors.append("Source archive or manifest could not be independently verified")
    report = {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Annual FSC company termination counts may not match retrospective TWSE security-event definitions",
            "Four-digit code length does not verify ordinary shares, issuer identity, or PIT listing interval",
            "Count differences are review leads, NOT evidence of 15 missing historical issuers",
            "Full historical membership, both-market daily OHLCV and durable artifact backup unverified",
        ],
        "next_stage_started": False, "historical_universe_verified": False,
    }
    (out / "quality_gate.json").write_text(json.dumps(
        report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fsc", type=Path, required=True)
    p.add_argument("--twse", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("twse-exit-definition-output"))
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.verify:
        r = verify(a.fsc, a.twse, a.out)
        print(json.dumps(r, ensure_ascii=False))
        raise SystemExit(r["exit_code"])
    r = generate(a.fsc, a.twse, a.out)
    print(json.dumps({k: r.get(k) for k in (
        "status", "observed_years", "fsc_known_exits", "twse_ex_post_records",
        "four_digit_records", "other_length_records",
        "raw_mismatch_years", "four_digit_mismatch_years", "reason",
    )}, ensure_ascii=False))


if __name__ == "__main__":
    main()
