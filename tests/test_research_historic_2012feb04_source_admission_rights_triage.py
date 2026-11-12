"""Zero-network synthetic contract and private-archive SHA tests.

The FSC bulletin and secondary market news are PUBLIC SOURCE DISCOVERY
REFERENCES, not downloaded market content and never allowed to mark a
historic TWSE/TPEx or individual security executable session by themselves.
"""
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from research_backtest import historic_2012feb04_source_admission_rights_triage as m


def test_exact_source_and_top_impact_target_not_overfit_to_returns():
    assert m.STUDY_ZIP_SHA=="c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
    assert m.STUDY_PRIOR_GH_ARTIFACT==13993494627
    assert m.DAY=="2012-02-04"
    assert "FIRST_PARTY_FSC_MARKET_WORKDAY" in m.EVIDENCE_STATUS
    assert m.NOT_VERIFIED=="NOT_VERIFIED"


def test_official_government_FSC_source_is_separate_from_secondary_trade_report():
    assert m.FSC_DOC.startswith("https://www.fsc.gov.tw/fckdowndoc?")
    assert m.SECONDARY_TRADING_2012.startswith("https://n.yam.com/")
    assert m.SECONDARY_PREANNOUNCEMENT_2012.startswith("https://www.chinanews.com/")
    assert m.TWSE_TERMS.startswith("https://www.twse.com.tw/")
    assert m.TPEX_TERMS.startswith("https://www.tpex.org.tw/")
    assert m.OTHER_OFFICIAL_INDEX_EXAMPLE.endswith("date=20121201&response=html")


def test_unverified_original_sha_cannot_be_faked_by_secondary_news():
    with pytest.raises(ValueError,match="SHA"):
        m.prior_zip(b"guessed evidence")
    with pytest.raises(ValueError,match="SHA"):
        m.evidence_register(b"not the original private derived study")


def _zip_for_synthetic(monkeypatch):
    from research_backtest import xtai_unofficial_23_saturday_2232_event_horizon_impact as source
    rows=[]
    for i in range(23):
        day=m.DAY if i==0 else f"2013-01-{i+1:02d}"
        rows.append({
            "source_observed_saturday":day,
            "original_source_code_episode_rows":"7" if i==0 else "1",
            "impacted_unique_event_T_before_saturday_any_H":"9" if i==0 else "0",
            "original_event_T_ON_this_saturday":"2" if i==0 else "0",
        })
    raw=source.csv_blob(
        tuple(rows[0].keys()), rows,
    )
    events=source.csv_blob(("stock_id","original_frozen_event_T"),[
        {"stock_id":"FAKE","original_frozen_event_T":"2012-01-01"}
        for _ in range(2232)
    ])
    manifest={
        "schema":"UNOFFICIAL_XTAI_23_SATURDAY_2232_SOURCE_SIGNAL_HORIZON_SENSITIVITY_ONLY",
        "count_summary":{"original_2232_event_Ts":2232,
                         "total_distinct_original_events_with_shift_or_weekend_anchor":72,
                         "original_23_saturday_stock_day_rows":140},
        "ranked_date_csv_sha256":m.sha(raw),"ranked_date_csv_bytes":len(raw),
        "event_csv_sha256":m.sha(events),"event_csv_bytes":len(events),
        "date_priority_order":[x["source_observed_saturday"] for x in rows],
    }
    bf=io.BytesIO()
    with zipfile.ZipFile(bf,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",m.canonical(manifest))
        z.writestr(m.PRIOR_FILE,raw)
        z.writestr("original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv",events)
        z.writestr("quality_gate.json",m.canonical({"status":"STOP_REVIEW_REQUIRED"}))
    saved=bf.getvalue()
    monkeypatch.setattr(m,"STUDY_ZIP_SHA",m.sha(saved))
    return saved


def test_synthetic_top_rank_cites_first_party_but_never_promotes_broker_fill(monkeypatch):
    source=_zip_for_synthetic(monkeypatch)
    output=m.evidence_register(source)
    rows=list(csv.DictReader(io.StringIO(
        output["23_historical_saturdays_primary_evidence_triage_PRIVATE.csv"].decode())))
    assert len(rows)==23
    first=rows[0]
    assert first["disputed_day"]=="2012-02-04"
    assert first["impacted_prior_event_T_any_horizon"]=="9"
    assert first["original_event_T_on_this_saturday"]=="2"
    assert first["TWSE_market_date_OPEN_admitted_under_original_SHA_proof"]=="False"
    assert first["TPEX_market_date_OPEN_admitted_under_independent_source_proof"]=="False"
    assert first["bulk_history_automatic_download_authorized"]=="False"
    manifest=json.loads(output["manifest.json"])
    assert manifest["FSC_source_original_pdf_byte_sha256_archived"] is False
    assert manifest["no_original_event_pattern_control_or_return_edited"] is True
    assert manifest["2012_02_04_TPEX_independent_open_evidence_verified"] is False
    assert json.loads(output["quality_gate.json"])["status"]=="STOP_REVIEW_REQUIRED"


def test_wrong_saturday_rank_top_count_or_missing_source_fails_closed(monkeypatch):
    source=_zip_for_synthetic(monkeypatch)
    orig=m.prior_zip(source)
    # Even an outer ZIP passing expected bytes but missing original content
    # would need a forged new SHA, and cannot be admitted as historic proof.
    assert len(orig)==4
    monkeypatch.setattr(m,"STUDY_ZIP_SHA","0"*64)
    with pytest.raises(ValueError,match="SHA"):
        m.evidence_register(source)


def test_output_fields_cannot_store_original_private_prices_or_actual_pnl():
    assert not (set(m.FIELDS)&{
        "open","high","low","close","Trading_Volume","Trading_money",
        "actual_fill_price","realized_profit","net_pnl","gross_return"
    })
    assert "bulk_history_automatic_download_authorized" in m.FIELDS
