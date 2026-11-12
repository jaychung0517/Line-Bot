"""Offline research-only 6149 historical TPEx date-keyed execution eligibility QA.

Pin and independently reparse THREE already-preserved PRIVATE GitHub artifact ZIPs:
- original April-June T/T+1 six code 6149 source-bar quote+status ledgers;
- original September six daily altered/periodic/stopped trading tables;
- original official TPEx archival page+monthly 6149 price series.

No network. 2 known risks: an absent 6149 row in a *special-status*
table does not mean normal trading; a retrospective dated snapshot is
not proven published by historical T-close. Neither price nor volume
proves an executable opening fill.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path

STOCK = "6149"
THREE_SIGNAL_ZIP_SHA = "b075a8d6c4a56cdc32fd57c0777b23d844839ff88517b19931162018139434d1"
SEPT_STATUS_ZIP_SHA = "079c5cc498099874e1e3df0acd29fbc7d30d5e56c8a18117a72d5d3ef20cd2c4"
OFFICIAL_MONTH_ZIP_SHA = "5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd"
STATE = "6149_THREE_WAY_TRADING_STATUS_WITH_OFFICIAL_ORIGINAL_SOURCE_AND_ASOF_GATES"
T_DATES = (
    ("2008-04-25", "2008-04-28"),
    ("2008-05-12", "2008-05-13"),
    ("2008-06-05", "2008-06-06"),
)
SEPT_DATES = ("2008-09-08", "2008-09-09", "2008-09-10",
              "2008-09-11", "2008-09-12", "2008-09-15")
STATUS_UNKNOWN = "UNKNOWN_NOT_LISTED_IN_SPECIAL_STATUS_TABLE"
STATUS_RESTRICTED = "CONFIRMED_RESTRICTED_PERIODIC_30MIN"
STATUS_STOPPED = "CONFIRMED_STOPPED_ON_THIS_DATE"
DENY = "DENY_EXPLICIT_STOPPED"
REVIEW = "REVIEW_NO_PIT_NORMAL_FILL_PROOF"
RESTRICTED_REVIEW = "REVIEW_REQUIRES_PERIODIC_AUCTION_FILL_MODEL"
CSV_COLUMNS = (
    "stock_id", "date", "source_status_archive", "source_daily_body_sha256",
    "official_reported_name", "day_special_status", "periodic_interval_minutes",
    "specific_date_trade_gate", "listed_in_special_status_table",
    "official_price_quote_present", "official_quoted_open", "official_quoted_close",
    "official_quote_volume_thousand_shares", "source_tplus1_leg",
    "signal_t_date", "tplus1_state_known_at_original_t_close",
    "historical_publication_timestamp_verified", "historic_ordinary_share_PIT_verified",
    "realistic_limit_order_fill_verified",
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canon(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def pinned_zip(raw: bytes, expected_sha: str, members: set[str]) -> dict[str, bytes]:
    if sha(raw) != expected_sha:
        raise ValueError("Immutable prior original source archive SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or set(names) != members:
            raise ValueError("Unexpected original archived source ZIP members")
        if z.testzip() is not None:
            raise ValueError("Original source ZIP CRC failure")
        return {name: z.read(name) for name in names}


def roc(day: str) -> str:
    from datetime import date
    d = date.fromisoformat(day)
    return f"{d.year - 1911}/{d.month:02d}/{d.day:02d}"


def report_status(body: bytes, day: str) -> dict:
    """Classify ONLY affirmative source row; do not infer absence as normal."""
    try:
        obj = json.loads(body)
    except (UnicodeError, ValueError):
        raise ValueError("Original official status JSON cannot be independently parsed")
    if obj.get("stat") != "ok" or not isinstance(obj.get("tables"), list):
        raise ValueError("Original official CHTM state/schema invalid")
    if obj.get("date") not in (day.replace("-", ""), day.replace("-", "/")):
        raise ValueError("Official response date does not match historical request day")
    required = ("證券代號", "證券名稱", "變更交易", "分盤交易",
                "分盤或管理股票撮合循環時間(分鐘)", "停止交易")
    hits = []
    for table in obj["tables"]:
        fields = table.get("fields", [])
        if not all(x in fields for x in required) or len(fields) != len(set(fields)):
            raise ValueError("Required official CHTM column missing or duplicated")
        for row in table.get("data", []):
            if len(row) != len(fields):
                raise ValueError("Wrong official status row shape")
            values = dict(zip(fields, row))
            if str(values["證券代號"]).strip() == STOCK:
                hits.append(values)
    if not hits:
        return dict(status=STATUS_UNKNOWN, name=None, minutes=None,
                    listed=False, gate=REVIEW)
    if len(hits) != 1:
        raise ValueError("Duplicate historical issuer code/status rows")
    row = hits[0]
    check = lambda x: str(x).strip() in ("Y", "y", "Ｙ", "ｙ")
    stopped = check(row["停止交易"])
    changed = check(row["變更交易"])
    periodic = check(row["分盤交易"])
    interval = str(row["分盤或管理股票撮合循環時間(分鐘)"]).strip()
    if stopped:
        if changed or periodic:
            raise ValueError("Conflicting stopped and active periodic flags")
        return dict(status=STATUS_STOPPED, name=str(row["證券名稱"]),
                    minutes=None, listed=True, gate=DENY)
    if periodic:
        if not changed or interval not in ("030", "30"):
            raise ValueError("Unverified periodic-auction state or batch interval")
        return dict(status=STATUS_RESTRICTED, name=str(row["證券名稱"]),
                    minutes=30, listed=True, gate=RESTRICTED_REVIEW)
    # A code row with any OTHER status (including changed-only) is not normal.
    return dict(status="OTHER_OFFICIAL_RESTRICTION_UNRESOLVED",
                name=str(row["證券名稱"]), minutes=None,
                listed=True, gate=REVIEW)


def september_month_rows(month_archive: dict) -> dict:
    manifest = json.loads(month_archive["manifest.json"])
    records = manifest["originals"]
    if manifest.get("requested") != 7 or len(records) != 7:
        raise ValueError("Original 6149 TPEx monthly source request manifest changed")
    found = [r for r in records if r.get("kind") == "monthly_code_6149_2008/09/01"]
    if len(found) != 1:
        raise ValueError("Original 6149 September quote month is missing")
    record = found[0]
    b = month_archive[record["source"]]
    if record["http"] != 200 or sha(b) != record["sha256"] or len(b) != record["bytes"]:
        raise ValueError("Original TPEx Sept quote source bytes did not replay")
    obj = json.loads(b)
    if obj.get("code") != STOCK or obj.get("stat") != "ok":
        raise ValueError("Original quote response issuer source changed")
    data = obj["tables"][0]["data"]
    if len(data) != 8 or data[-1][0] != "97/09/10":
        raise ValueError("Original September TPEx quote coverage drift")
    result = {}
    for record in data:
        if len(record) < 7:
            raise ValueError("Original TPEx quote row incomplete")
        iso = "2008-" + record[0].split("/")[1] + "-" + record[0].split("/")[2]
        if iso in result:
            raise ValueError("Repeated official historical quote day")
        result[iso] = {
            "open": None if record[3] == "--" else float(str(record[3]).replace(",", "")),
            "close": None if record[6] == "--" else float(str(record[6]).replace(",", "")),
            "thousand_shares": int(str(record[1]).replace(",", "")),
        }
    if result["2008-09-10"]["close"] != 1.84 or result["2008-09-10"]["thousand_shares"] != 60:
        raise ValueError("Previously independently sourced last-traded 6149 quote changed")
    return result


def derived(leg_archive_raw: bytes, sep_archive_raw: bytes, month_archive_raw: bytes) -> dict[str, bytes]:
    six = pinned_zip(leg_archive_raw, THREE_SIGNAL_ZIP_SHA,
                     {"manifest.json", "quality_gate.json", "independent_qa.json"} |
                     {f"official_original/{i:02d}.json" for i in range(1, 9)})
    sep = pinned_zip(sep_archive_raw, SEPT_STATUS_ZIP_SHA,
                     {"manifest.json", "quality_gate.json", "independent_qa.json"} |
                     {f"private_official/status_{s.replace('-', '_')}.json" for s in SEPT_DATES})
    months = pinned_zip(month_archive_raw, OFFICIAL_MONTH_ZIP_SHA,
                        {"manifest.json", "quality_gate.json", "independent_qa.json"} |
                        {f"official_original/response_{i:02d}.bin" for i in range(1, 8)})
    leg_manifest, sep_manifest = (json.loads(six["manifest.json"]), json.loads(sep["manifest.json"]))
    if (leg_manifest["performed_requests"] != 8 or
        leg_manifest.get("source_original_full_market_events") != 2232 or
        leg_manifest.get("source_original_6149_events") != 75 or
        leg_manifest.get("source_frozen_post_2008_04_09_signals") != 3 or
        leg_manifest.get("source_blocked") is not False or
        leg_manifest.get("previous_official_6149_source_sha256") != OFFICIAL_MONTH_ZIP_SHA or
        sep_manifest["performed"] != 6 or sep_manifest.get("blocked") is not False):
        raise ValueError("Original archive source denominators/provenance mismatch")
    if (leg_manifest["frozen_original_source_T_and_Tplus1"] !=
        [list(pair) for pair in T_DATES] or
        sep_manifest["fixed_days_requested"] != [s.replace("-", "/") for s in SEPT_DATES]):
        raise ValueError("Original preregistered trade dates have changed")
    if (json.loads(six["quality_gate.json"])["status"] != "STOP_REVIEW_REQUIRED"
        or json.loads(sep["quality_gate.json"])["status"] != "STOP_REVIEW_REQUIRED"):
        raise ValueError("Original sources were not successfully source-verified")
    original_legs = leg_manifest["six_original_legs_with_bitemporal_status"]
    if len(original_legs) != 6:
        raise ValueError("Original six source event/entry legs changed")
    exact_legs = {(t, t, "T") for t,_ in T_DATES} | {(t, e, "Tplus1") for t,e in T_DATES}
    if {(r["original_signal_T"], r["day"], r["leg"]) for r in original_legs} != exact_legs:
        raise ValueError("Frozen original 3-event 6-leg identity changed")
    raw_status = {}
    for r in leg_manifest["original_responses"]:
        key = r["kind"], r["request"]
        b = six.get(r["raw_source_file"])
        if (b is None or r["http_status"] != 200 or
            sha(b) != r["sha256"] or len(b) != r["bytes"]):
            raise ValueError("Original April–June TPEx response not byte-verifiable")
        if r["kind"] == "status":
            day = r["request"].replace("/", "-")
            raw_status[day] = (b, r["sha256"])
    sep_status = {}
    for r in sep_manifest["status_entries"]:
        day = r["day"].replace("/", "-")
        b = sep.get(r["source"])
        if (b is None or r["http"] != 200 or
            sha(b) != r["sha256"] or len(b) != r["bytes"]):
            raise ValueError("Original September TPEx source not byte-verifiable")
        sep_status[day] = (b, r["sha256"])
    if set(raw_status) != {x for pair in T_DATES for x in pair} or set(sep_status) != set(SEPT_DATES):
        raise ValueError("Original 6149 historical status day coverage changed")
    quoted_september = september_month_rows(months)
    by_day = {row["day"]: row for row in original_legs}
    rows = []
    for day in sorted(set(raw_status) | set(sep_status)):
        source_archive, b, hashed = (
            ("APR_JUN_3_SIGNALS", *raw_status[day])
            if day in raw_status else ("SEP_SIX_DATES", *sep_status[day])
        )
        classification = report_status(b, day)
        original_leg = by_day.get(day)
        if original_leg is not None:
            known = original_leg["official_status"]
            if known != "NO_6149_ROW_UNCONFIRMED" or classification["status"] != STATUS_UNKNOWN:
                raise ValueError("Earlier actual T/T+1 status did not reproduce")
            quote = original_leg["official_quote"]
            if (not original_leg["official_quoted_row_found"] or not quote or
                original_leg["official_to_provider_open_price_same"] is not True or
                abs(float(quote["quoted_close"]) - original_leg["provider_close"]) > 1e-8 or
                abs(int(quote["trade_volume_thousand_shares"]) * 1000 -
                    int(original_leg["provider_volume_shares"])) > 500):
                raise ValueError("Frozen six official quote+source price/volume checks drifted")
            q = dict(open=quote["quoted_open"], close=quote["quoted_close"],
                     thousand_shares=quote["trade_volume_thousand_shares"])
            tplus1 = original_leg["leg"] == "Tplus1"
            tdate = original_leg["original_signal_T"]
        else:
            quote = quoted_september.get(day)
            q = quote or {}
            tplus1 = False
            tdate = None
        rows.append({
            "stock_id": STOCK, "date": day,
            "source_status_archive": source_archive, "source_daily_body_sha256": hashed,
            "official_reported_name": classification["name"],
            "day_special_status": classification["status"],
            "periodic_interval_minutes": classification["minutes"],
            "specific_date_trade_gate": classification["gate"],
            "listed_in_special_status_table": classification["listed"],
            "official_price_quote_present": bool(q),
            "official_quoted_open": q.get("open"),
            "official_quoted_close": q.get("close"),
            "official_quote_volume_thousand_shares": q.get("thousand_shares"),
            "source_tplus1_leg": tplus1, "signal_t_date": tdate,
            "tplus1_state_known_at_original_t_close": False,
            "historical_publication_timestamp_verified": False,
            "historic_ordinary_share_PIT_verified": False,
            "realistic_limit_order_fill_verified": False,
        })
    counts = {s: sum(r["day_special_status"] == s for r in rows)
              for s in (STATUS_UNKNOWN, STATUS_RESTRICTED, STATUS_STOPPED)}
    if len(rows) != 12 or counts != {
        STATUS_UNKNOWN: 8, STATUS_RESTRICTED: 3, STATUS_STOPPED: 1
    }:
        raise ValueError("12 immutable dated original sources produced unexpected trading-risk classifications")
    if any(r["specific_date_trade_gate"] not in (DENY, REVIEW, RESTRICTED_REVIEW)
           for r in rows):
        raise ValueError("Unknown issuer-day status must fail closed, not PASS")
    out_csv = io.StringIO(newline="")
    writer = csv.DictWriter(out_csv, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csv_bytes = out_csv.getvalue().encode("utf-8")
    manifest = {
        "schema_version": 1, "state": STATE,
        "source_6149_three_signal_ZIP_SHA256": THREE_SIGNAL_ZIP_SHA,
        "source_6149_september_status_ZIP_SHA256": SEPT_STATUS_ZIP_SHA,
        "source_6149_official_months_ZIP_SHA256": OFFICIAL_MONTH_ZIP_SHA,
        "original_16_source_events_untouched": 2232,
        "original_6149_source_events_untouched": 75,
        "historical_status_snapshots": 12,
        "snapshot_status_counts": counts,
        "official_T_Tplus1_source_price_matches": 6,
        "original_frozen_signal_pairs": [list(pair) for pair in T_DATES],
        "all_12_states_are_from_SHA_pinned_original_TPEx_source": True,
        "did_not_make_any_new_http_or_finmind_requests": True,
        "did_not_change_original_stock_signal_control_or_fill_simulator": True,
        "unknown_status_is_NEVER_assumed_normal": True,
        "periodic_30min_is_NOT_normal_opening_auction": True,
        "2008_september_status_NOT_backdated_into_april_may_june": True,
        "2008_09_15_stopped_but_first_effective_halt_start_NOT_verified": True,
        "original_publication_timestamp_at_T_close_verified": False,
        "realistic_Tplus1_fill_and_aftercost_pnl_verified": False,
        "entire_2006_2025_TWSE_TPEx_PIT_issuer_days_verified": False,
        "complete_historical_6149_issuer_identity_and_all_company_actions_verified": False,
        "finmind_original_source_PRIVATE_NONCOMMERCIAL_ONLY": True,
        "ledger_csv_sha256": sha(csv_bytes),
        "ledger_csv_bytes": len(csv_bytes),
    }
    return {
        "6149_official_historic_day_trading_gates.csv": csv_bytes,
        "manifest.json": canon(manifest),
        "quality_gate.json": canon({
            "status": "STOP_REVIEW_REQUIRED", "errors": [],
            "can_auto_enable_real_trades": False,
            "can_claim_normal_trading_on_missing_row": False,
            "has_historical_PIT_publication_timestamp": False,
            "source_replay_verified": True,
        }),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--three-signal-zip", type=Path, required=True)
    p.add_argument("--sep-status-zip", type=Path, required=True)
    p.add_argument("--official-month-zip", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    files = derived(a.three_signal_zip.read_bytes(), a.sep_status_zip.read_bytes(),
                    a.official_month_zip.read_bytes())
    if a.verify:
        for name, data in files.items():
            f = a.out / name
            if f.is_symlink() or not f.is_file() or f.read_bytes() != data:
                raise ValueError("Independent archival-source reprocessing differs byte-for-byte: " + name)
    else:
        a.out.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            (a.out / name).write_bytes(data)
    m = json.loads(files["manifest.json"])
    print(json.dumps({
        "status": "STOP_REVIEW_REQUIRED",
        "original_events": m["original_16_source_events_untouched"],
        "official_snapshots": m["historical_status_snapshots"],
        "classifications": m["snapshot_status_counts"],
        "source_T_and_Tplus1_quotes_reproduced": m["official_T_Tplus1_source_price_matches"],
        "verify": a.verify,
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
