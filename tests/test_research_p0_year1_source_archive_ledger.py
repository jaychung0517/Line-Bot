"""Synthetic, offline, no real market quotes or vendor HTTP."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from research_backtest import p0_year1_source_archive_ledger as m


def original_archive(path, *, twse_date="1151112", tpex_date="1151112", twse_close="25.5", malformed=False):
    manifest={
        "schema": m.SOURCE_SCHEMA,
        "dataset_specific_license": m.LICENSE,
        "license_url": m.LICENSE_URL,
        "no_recurring_backfill_or_bulk_provider_crawl": True,
        "full_time_series_and_PIT_not_proven": True,
        "sources":[],
    }
    blobs={}
    for market,spec in m.SOURCES.items():
        source_day = twse_date if market == "TWSE" else tpex_date
        fields = spec["fields"]
        rows=[]
        for i in range(105):
            code = f"{3000+i:04d}"
            vals=[source_day,code, f"SYNTHETIC_{code}","25","26","24",twse_close if market=="TWSE" else "25.5","10000","250000"]
            rows.append(dict(zip(fields, vals)))
        raw = json.dumps(rows,ensure_ascii=False).encode()
        blobs[spec["file"]] = raw
        manifest["sources"].append({
            **{k:spec[k] for k in ("id","government_dataset_id","url","file")},
            "state":"OBSERVED_VALID_SOURCE_SNAPSHOT",
            "sha256":m.sha256(raw),
            "bytes":len(raw),
            "summary":{
                "source_date":m.iso_day(source_day).isoformat(),
                "all_security_rows":105,
                "unique_source_day_instrument_keys":105,
                "valid_positive_original_price_and_share_rows":105,
                "nonpriced_or_no_trade_source_rows":0,
            },
        })
    if malformed:
        manifest["sources"][0]["sha256"]="f"*64
    blobs["manifest.json"]=json.dumps(manifest,ensure_ascii=False).encode()
    blobs["quality_gate.json"]=json.dumps({"status":"STOP_REVIEW_REQUIRED"}).encode()
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,raw in blobs.items():
            z.writestr(name,raw)
    return path


def test_two_archives_dedupe_same_twse_day_and_retain_second_tpex_day(tmp_path):
    a=original_archive(tmp_path/"a.zip")
    b=original_archive(tmp_path/"b.zip",tpex_date="1151113")
    report, monthly, unique=m.audit([a,b])
    assert report["archive_count"]==2
    assert report["unique_verified_market_source_days"]==3
    assert report["ambiguous_market_days"]==0
    assert report["verified_all_security_source_rows"]==315
    assert report["verified_all_security_priced_rows"]==315
    assert len(monthly)==26
    assert sum(row["verified_unique_source_days"] for row in monthly)==3
    assert len(unique)==3
    assert next(x for x in unique if x["market"]=="TWSE")["archive_occurrences"]==2
    assert report["quality_gate"]=="STOP_REVIEW_REQUIRED"
    assert report["year1_historical_issuer_day_denominator"]=="UNKNOWN"
    assert report["strategy_analysis"]=="NOT_PERFORMED"


def test_ambiguity_preserves_both_versions_and_excludes_market_day_from_accepted(tmp_path):
    a=original_archive(tmp_path/"a.zip")
    b=original_archive(tmp_path/"b.zip",twse_close="25.75")
    report, monthly, ledger=m.audit([a,b])
    assert report["ambiguous_market_days"]==1
    assert report["unique_verified_market_source_days"]==1
    assert report["deduplicated_source_versions"]==3
    assert sum(x["ambiguous_revision_days"] for x in monthly)==1
    assert len([x for x in ledger if x["market"]=="TWSE"])==2


def test_reject_tampered_source_sha_without_silently_admitting(tmp_path):
    p=original_archive(tmp_path/"bad.zip",malformed=True)
    with pytest.raises(ValueError,match="SHA"):
        m.audit([p])


def test_fail_closed_if_source_dataset_id_swapped(tmp_path):
    p=original_archive(tmp_path/"a.zip")
    with zipfile.ZipFile(p) as z:
        payload={n:z.read(n) for n in z.namelist()}
    data=json.loads(payload["manifest.json"])
    data["sources"][1]["government_dataset_id"]="11549"
    payload["manifest.json"]=json.dumps(data,ensure_ascii=False).encode()
    with zipfile.ZipFile(p,"w") as z:
        for name,b in payload.items():z.writestr(name,b)
    with pytest.raises(ValueError,match="swapped"):
        m.audit([p])


def test_output_is_files_only_no_automatic_backtest_and_no_overwrite(tmp_path):
    p=original_archive(tmp_path/"a.zip")
    out=tmp_path/"result"
    r=m.run([p],out)
    assert r["verified_all_security_source_rows"]==210
    with pytest.raises(FileExistsError): m.run([p],out)
    expected={"year1_source_ledger.json","year1_market_month_coverage.csv",
              "year1_verified_source_days.csv","output_manifest.json"}
    assert {x.name for x in out.iterdir()}==expected
    manifest=json.loads((out/"output_manifest.json").read_text())
    for name,rec in manifest.items():
        blob=(out/name).read_bytes()
        assert m.sha256(blob)==rec["sha256"]
        assert len(blob)==rec["bytes"]
    with (out/"year1_market_month_coverage.csv").open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==26
    assert all(x["year1_admitted"]=="NO" for x in rows)


def test_historical_input_dates_do_not_claim_latest_year_coverage(tmp_path):
    p=original_archive(tmp_path/"historical.zip",twse_date="1140102",tpex_date="1140102")
    report,monthly,source=m.audit([p])
    assert report["unique_verified_market_source_days"]==0
    assert not source
    assert all(row["verified_unique_source_days"]==0 for row in monthly)


def test_disallow_zip_member_path_traversal(tmp_path):
    p=tmp_path/"x.zip"
    with zipfile.ZipFile(p,"w") as z:
        z.writestr("../bad.txt","x")
    with pytest.raises(ValueError,match="Unsafe"):
        m.audit([p])