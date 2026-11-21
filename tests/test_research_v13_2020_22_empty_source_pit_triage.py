"""No-network, no raw-price exfiltration checks for frozen 2020–22 QA."""
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from research_backtest import v13_2020_22_empty_source_pit_triage as m


CODES = ["1101", "1234", "2330", "9999"]
PROVENANCE = {"info_original_zip_sha256": "a"*64, "delist_original_zip_sha256": "b"*64}


def observed(price=0, date=None):
    return {
        "source_rows": price,
        "priced_valid_source_bars": price,
        "first_observed_date": date,
    }


def record(priced=False, year="2023"):
    obs = observed(120, f"{year}-01-03") if priced else observed()
    return {
        "state":m.REPLAYED if priced else m.REVIEW,
        "archive_run_id":"123456789",
        "raw_response_sha256":"0"*64,
        "source_observed":obs,
    }


def state(recent=False):
    if recent:
        statuses = {
            "1101":record(True, "2023"),
            "1234":record(True, "2024"),
            "2330":record(False),
            "9999":record(True, "2025"),
        }
        schema,start,end = m.WINDOWS[1]
    else:
        statuses = {
            "1101":record(True, "2020"),
            "1234":record(False),
            "2330":record(False),
            "9999":record(True, "2022"),
        }
        schema,start,end = m.WINDOWS[0]
    return {
        "schema": schema,
        "requested_start":start,
        "requested_end":end,
        "quality_gate":m.ORDINARY_GATE,
        "first_formal_all_market_backtest_enabled":False,
        "full_company_actions_verified":False,
        "full_historical_ordinary_issuer_day_coverage":False,
        "codes":CODES,
        "completed":statuses,
        "source_provenance":PROVENANCE,
    }


def archive(path, payload, *, bad_manifest=False):
    blob = json.dumps(payload).encode()
    manifest = {"files":[{"path":"state.json","bytes":len(blob),
                          "sha256":"bad" if bad_manifest else hashlib.sha256(blob).hexdigest()}]}
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("state.json",blob)
        z.writestr("_backup_integrity.json",json.dumps(manifest))
    return path


def test_2020_22_replied_source_zeros_are_not_unfinished_GETs(tmp_path):
    old=archive(tmp_path/"old.zip",state())
    new=archive(tmp_path/"new.zip",state(True))
    report,rows=m.triage(old,new,roster_count=4)
    assert report["fully_replied_2020_2022"]==4
    assert report["2020_2022_zero_source_row_codes"]==2
    assert report["zero_response_recent_price_detected"]==1
    assert report["zero_response_both_periods"]==1
    assert report["later_first_observed_price_year_count"]=={"2024":1}
    assert report["not_a_missing_download_backlog"]
    assert rows[0]["triage"]==m.REVIEW_LATER
    assert rows[1]["triage"]==m.REVIEW_BOTH
    assert all(r["official_listing_date_verified"] is False for r in rows)
    assert all(r["repeat_existing_2020_2022_GET_required"] is False for r in rows)
    assert not report["official_issuer_day_PIT_accepted"]


def test_refuses_corrupt_private_state_sha(tmp_path):
    old=archive(tmp_path/"old.zip",state(),bad_manifest=True)
    new=archive(tmp_path/"new.zip",state(True))
    with pytest.raises(ValueError,match="SHA256"):
        m.triage(old,new,roster_count=4)


def test_refuses_wrong_roster_or_historical_scope(tmp_path):
    old=archive(tmp_path/"old.zip",state())
    newer=state(True)
    newer["codes"] = list(reversed(CODES))
    new=archive(tmp_path/"new.zip",newer)
    with pytest.raises(ValueError,match="census"):
        m.triage(old,new,roster_count=4)
    newer=state(True)
    newer["requested_start"]="2022-01-01"
    new=archive(tmp_path/"new.zip",newer)
    with pytest.raises(ValueError,match="identity"):
        m.triage(old,new,roster_count=4)


def test_does_not_hide_source_schema_anomalies_or_fake_formal_pit(tmp_path):
    wrong=state()
    wrong["completed"]["1234"]["source_observed"]["source_rows"]=1
    old=archive(tmp_path/"old.zip",wrong)
    newer=archive(tmp_path/"new.zip",state(True))
    with pytest.raises(ValueError,match="strictly zero-row"):
        m.triage(old,new,roster_count=4)
    wrong=state()
    wrong["first_formal_all_market_backtest_enabled"]=True
    old=archive(tmp_path/"old.zip",wrong)
    with pytest.raises(ValueError,match="PIT acceptance"):
        m.triage(old,new,roster_count=4)
