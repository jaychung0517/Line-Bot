"""Two-source official company master: offline no HTTP, no daily market data."""
import json
from pathlib import Path
import pytest
from research_backtest import p0_year1_ogd_current_company_master as m


def fake_csv(market):
    head = "上市日期" if market == "TWSE" else "上櫃日期"
    rows=["出表日期,公司代號,公司名稱,營利事業統一編號,"+head]
    for i in range(1000,1110):
        rows.append(f"1151114,{i},測試公司{i},12345678,2020/01/01")
    return ("\ufeff"+"\n".join(rows)+"\n").encode("utf-8")


def test_official_source_contract_no_token_and_current_only():
    assert list(m.SOURCES)==["TWSE","TPEX"]
    assert m.SOURCES["TWSE"][1]=="18419"
    assert m.SOURCES["TPEX"][1]=="25036"
    assert all("mopsfin.twse.com.tw/opendata/t187ap03_" in x[0] for x in m.SOURCES.values())


def test_two_market_csv_schema_parses_and_no_historical_pit_claim():
    for venue in m.SOURCES:
        s=m.inspect(venue,fake_csv(venue))
        assert s["company_rows"]==110
        assert s["blank_business_id"]==0
        assert s["positive_membership_only_at_source_reporting_asof_not_full_2025_2026_PIT"] is True


def test_incomplete_tax_identity_or_duplicate_code_fails():
    raw=fake_csv("TWSE")
    with pytest.raises(ValueError,match="Repeated company code"):
        m.inspect("TWSE",raw+raw.splitlines()[-1]+b"\n")
    with pytest.raises(ValueError,match="tax"):
        m.inspect("TWSE",raw.replace(b"12345678",b"ABCDEF00"))


def test_reproducible_two_source_original_shas_and_corruption(tmp_path):
    out=tmp_path/"data"
    obj=m.collect(out,provider=fake_csv)
    assert len(obj["sources"])==2
    assert m.verify(out)["originals_SHA_verified"] is True
    p=out/"original/TPEX_t187ap03_current.csv"
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(out)


def test_missing_both_source_history_does_not_approve_full_year(tmp_path):
    out=tmp_path/"data"
    obj=m.collect(out,provider=fake_csv)
    assert obj["historical_2025_2026_positive_issuer_day_verified"] is False
    assert obj["source_only_no_stock_strategy"] is True
    assert obj["quality_gate"]=="STOP_REVIEW_REQUIRED"
    (out/"manifest.json").write_text(json.dumps({**obj,"quality_gate":"COMPLETE"}))
    with pytest.raises(ValueError,match="gate"):
        m.verify(out)
