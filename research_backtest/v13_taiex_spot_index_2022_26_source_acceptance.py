"""2022-2026 TAIEX *spot PRICE* daily-source acceptance gate.

Research-only, offline and fail-closed. NEVER downloads TWSE historical
webpage pages, bypasses 403/429, assumes all monthly OGD history is licensed,
or uses FinMind TaiwanStockTotalReturnIndex as spot price.

Two requirements are independently enforced:
  (A) user-authorized provenance + original SHA256 for complete price rows
  (B) independent TWSE trading calendar and year-by-year official spot checks
An owner-private FinMind TradingDate archive is a provisional independent
vendor calendar, NOT an official completed issuer/session certificate.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Mapping

START = "2022-01-01"
END = "2026-11-13"
WARMUP_START = "2021-09-01"
CANDIDATE_KIND = "TAIEX_SPOT_PRICE"
BANNED = {"TaiwanStockTotalReturnIndex", "TAIEX_TOTAL_RETURN",
          "benchmark_return:發行量加權股價報酬指數"}
ALLOWED = {
    ("TWSE_GOV_OPEN_11755", "indicesReport/MI_5MINS_HIST"),
    ("FINLAB_LICENSED_EXPORT", "taiex_total_index:收盤指數"),
    ("TWSE_OWNER_MANUALLY_AUTHORIZED", "indicesReport/MI_5MINS_HIST"),
}


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _date(value) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected explicit date text")
    s = value.strip()
    if "/" in s:
        parts = s.split("/")
        if len(parts) != 3:
            raise ValueError("Invalid year/month/day date")
        year = int(parts[0])
        if year < 1911:
            year += 1911
        return date(year, int(parts[1]), int(parts[2])).isoformat()
    return date.fromisoformat(s).isoformat()


def read_authorized_price_csv(raw: bytes, manifest: Mapping) -> dict[str, float]:
    """Accept explicit dated price export; provider permission is not inferred.

    The manifest must be generated *before* accepting an export, and provide
    SHA and an owner authorization reference. A link to a public provider
    documentation page alone is not proof of the owner's paid entitlement.
    """
    if manifest.get("index_kind") != CANDIDATE_KIND or \
            manifest.get("dataset") in BANNED or \
            (manifest.get("provider"), manifest.get("dataset")) not in ALLOWED:
        raise ValueError("Not a recognized TAIEX spot price source")
    if not manifest.get("authorized_by_owner") or not isinstance(
            manifest.get("authorization_reference"), str
    ) or not manifest.get("authorization_reference").strip():
        raise ValueError("Original history export authorization not documented")
    if manifest.get("usage_scope") != "OWNER_PRIVATE_RESEARCH":
        raise ValueError("This owner-only research cannot redistribute vendor data")
    expected = manifest.get("original_sha256")
    if not isinstance(expected, str) or len(expected) != 64 or \
            any(x not in "0123456789abcdef" for x in expected) or \
            digest(raw) != expected:
        raise ValueError("Original price source SHA256 not verified")
    if not isinstance(raw, bytes) or not raw:
        raise ValueError("Missing original price CSV")
    try:
        body = raw.decode("utf-8-sig")
    except UnicodeError as e:
        raise ValueError("Original source not UTF8 CSV") from e
    if "<html" in body[:1024].lower():
        raise ValueError("HTML substituted for source CSV")
    rows = csv.DictReader(io.StringIO(body))
    day_field = manifest.get("date_column")
    cl_field = manifest.get("close_column")
    if not rows.fieldnames or day_field not in rows.fieldnames or cl_field not in rows.fieldnames or day_field == cl_field:
        raise ValueError("Exact source date/close columns not independently mapped")
    out = {}
    for r in rows:
        d = _date(r[day_field])
        try:
            value = float(r[cl_field].strip().replace(",", ""))
        except (TypeError, ValueError) as e:
            raise ValueError("Bad original spot price") from e
        if not math.isfinite(value) or value <= 0 or d in out:
            raise ValueError("Nonfinite, nonpositive or duplicate source close")
        out[d] = value
    if not out:
        raise ValueError("Empty original spot export")
    return out


def calendar_from_finmind_original(raw: bytes, sha256: str,
                                   *, asof_date: str = END) -> list[str]:
    """Existing licensed private TradingDate original response, not official."""
    if digest(raw) != sha256:
        raise ValueError("TradingDate raw response SHA invalid")
    obj = json.loads(raw)
    if obj.get("status") != 200 or not isinstance(obj.get("data"), list):
        raise ValueError("Vendor trading dates response not verified")
    all_dates = [_date(r["date"]) for r in obj["data"]]
    if len(all_dates) != len(set(all_dates)):
        raise ValueError("Duplicate trading dates in original response")
    return sorted(d for d in all_dates if WARMUP_START <= d <= asof_date)


def coverage_report(price: Mapping[str,float], independent_dates: list[str],
                    *, issuer: str, source_status: str,
                    official_session_calendar_verified: bool = False,
                    official_spot_checks: Mapping[str,tuple[str,float,str]] | None = None) -> dict:
    """Fail-closed complete-market-source intake, no EMA strategy simulation.

    Official spot checks map a YYYY-MM-DD key to (official source ID,
    original official close, independently archived official raw SHA256).
    Two verified dates/year are required as conservative acceptance minimum;
    they cannot repair missing daily data.
    """
    if issuer != "TAIEX_SPOT_PRICE":
        raise ValueError("Total-return or other index identity mismatch")
    if independent_dates != sorted(set(independent_dates)):
        raise ValueError("Calendar is not unique and strictly sorted")
    if any(_date(d) != d for d in independent_dates):
        raise ValueError("Non-ISO independent trading days")
    needed = [d for d in independent_dates if START <= d <= END]
    warm = [d for d in independent_dates if WARMUP_START <= d < START]
    if not needed or len(warm) < 60:
        raise ValueError("Independent calendar missing requested dates/warmup")
    missing = [d for d in needed if d not in price]
    missing_warm = [d for d in warm if d not in price]
    unexpected = sorted(d for d in price if START <= d <= END and d not in needed)
    years = sorted({d[:4] for d in needed})
    official_spot_checks = official_spot_checks or {}
    spot_count = Counter()
    mismatches = []
    for day, (source, value, sha) in official_spot_checks.items():
        if day not in needed or not source or len(sha) != 64:
            raise ValueError("Official spot-check missing source, SHA, or target date")
        if day not in price or not math.isclose(price[day], value, abs_tol=0.02):
            mismatches.append(day)
        else:
            spot_count[day[:4]] += 1
    count_expected = Counter(d[:4] for d in needed)
    count_valid = Counter(d[:4] for d in needed if d in price)
    per_year = {
        y: {
            "expected_from_independent_vendor_calendar": count_expected[y],
            "available_price_index_dates": count_valid[y],
            "missing": count_expected[y] - count_valid[y],
            "official_spot_checks_passed": spot_count[y],
        } for y in years
    }
    complete_source = (
        source_status == "OWNER_AUTHORIZED_SHA_VALIDATED"
        and not missing and not missing_warm and not unexpected
    )
    independently_confirmed = (
        official_session_calendar_verified
        and all(spot_count[y] >= 2 for y in years)
        and not mismatches
    )
    if not complete_source:
        gate = "STOP_INCOMPLETE_SOURCE_OR_LICENSE"
    elif not independently_confirmed:
        gate = "STOP_PENDING_OFFICIAL_SESSION_AND_PRICE_CROSSCHECK"
    else:
        gate = "SOURCE_ACCEPTED_FOR_ASOF_T_INDEX_EMA_RESEARCH"
    return {
        "schema": "TAIEX_SPOT_2022_2026_DAILY_SOURCE_QA_V1",
        "state": gate,
        "market_filters_simulated": False,
        "price_series": "TAIEX_SPOT_PRICE_ONLY",
        "source_authorization_state": source_status,
        "calendar_status": ("OFFICIAL_VERIFIED" if official_session_calendar_verified
                            else "FINMIND_PRIVATE_VENDOR_PROXY_ONLY"),
        "expected_sessions_2022_through_2026_11_13": len(needed),
        "observed_matched_sessions": len(needed)-len(missing),
        "pre_2022_warmup_sessions_expected": len(warm),
        "pre_2022_warmup_sessions_missing": len(missing_warm),
        "unexpected_index_dates_in_window": unexpected,
        "missing_index_dates": missing,
        "missing_warmup_dates": missing_warm,
        "spot_check_mismatches": mismatches,
        "per_year": per_year,
        "ready_for_market_filter_replay": gate == "SOURCE_ACCEPTED_FOR_ASOF_T_INDEX_EMA_RESEARCH",
        "rights_or_gaps_never_imputed": True,
    }


def check_archive(price_csv: Path | None, source_manifest: Path | None,
                  tradingdate_raw: Path, tradingdate_sha256: str) -> dict:
    """CLI for owner-private local source, no network and no outside mutation."""
    cal = calendar_from_finmind_original(
        tradingdate_raw.read_bytes(), tradingdate_sha256
    )
    if price_csv is None or source_manifest is None:
        prices = {}
        status = "SOURCE_NOT_PROVIDED"
    else:
        meta = json.loads(source_manifest.read_text(encoding="utf-8"))
        prices = read_authorized_price_csv(price_csv.read_bytes(), meta)
        status = "OWNER_AUTHORIZED_SHA_VALIDATED"
    return coverage_report(prices, cal, issuer=CANDIDATE_KIND,
                           source_status=status)


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Owner-private TAIEX spot index source-only QA")
    ap.add_argument("--tradingdate-original",type=Path,required=True)
    ap.add_argument("--tradingdate-sha256",required=True)
    ap.add_argument("--price-csv",type=Path)
    ap.add_argument("--source-manifest",type=Path)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    if bool(args.price_csv) != bool(args.source_manifest):
        ap.error("--price-csv and --source-manifest must be supplied together")
    report=check_archive(args.price_csv,args.source_manifest,
                         args.tradingdate_original,args.tradingdate_sha256)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,
                        indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({k:report[k] for k in (
        "state","expected_sessions_2022_through_2026_11_13",
        "observed_matched_sessions","pre_2022_warmup_sessions_expected",
        "ready_for_market_filter_replay")},ensure_ascii=False))
    return 0 if report["ready_for_market_filter_replay"] else 2

if __name__=="__main__":
    raise SystemExit(main())
