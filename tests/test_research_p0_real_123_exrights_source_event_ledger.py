"""Offline source-driven 123 ex-rights event ledger tests: no extra provider GET."""
import csv
import io
import json

import pytest

from research_backtest import p0_real_123_exrights_source_event_ledger as m
from research_backtest import p0_exrights_ogd_three_source_snapshots as original


def sample(spec):
    did=spec["dataset_id"]
    vals={
        "89748":{
            "Date":"1151113","Code":"006208","Name":"ETF_SHAPE_NOT_STOCK",
            "Exdividend":"息","CashDividend":"0.054000",
            "StockDividendRatio":"0.000000",
            "SubscriptionRatio":"","SubscriptionPricePerShare":"",
        },
        "11633":{
            "Date":"1151116","SecuritiesCompanyCode":"3321",
            "CompanyName":"TEST_OTC_CALC", "ExRightsDiviend":"除權",
            "CashDividend":"0.000000","StockDivdendThousandShares":"180.00000000",
            "CashCapitalIncreaseShares":"0","ExRightsDiviendQuote":"35.40",
        },
        "11634":{
            "ExRrightsExDividendDate":"1160105","SecuritiesCompanyCode":"00999C",
            "CompanyName":"TEST_OTC_FUTURE", "ExRrightsExDividend":"除息",
            "CashDividend":"0.05400000", "StockDividendRatio":"0",
            "SubscriptionRatioToNewSharesIssued":"0.0",
        },
    }
    return vals[did]


def test_actual_three_official_frozen_source_rights_and_row_counts():
    assert m.PINNED_ORIGINAL_ZIP_SHA=="a7de854951eab30df01e87cefab4258b3610b77feced83e3dcd4deb31ed5bc79"
    assert m.SOURCE_ARTIFACT_ID==14028775203
    assert m.SOURCE_COUNT=={"89748":52,"11633":10,"11634":61}
    assert set(m.SOURCE_DATE_FIELD)==set(m.SOURCE_COUNT)


def test_twse_preview_preserves_cash_decimal_and_not_stock_classification():
    s=original.SOURCES[0]
    row=m.normalized_record(sample(s),s,0,"a"*64,"2026-11-13T10:17:00+00:00")
    assert row["source_event_date"]=="2026-11-13"
    assert row["source_cash_dividend_raw"]=="0.054000"
    assert row["source_stock_distribution_ratio_raw"]=="0.000000"
    assert row["source_stock_dividend_per_thousand_raw"]==""
    assert row["source_security_code"]=="006208"
    assert row["original_stable_PIT_issuer_ordinary_share_verified"] is False
    assert row["original_entitlement_record_and_payment_verified"] is False


def test_tpex_calc_has_reference_price_and_source_stock_per_thousand_NOT_same_as_ratio():
    s=original.SOURCES[1]
    row=m.normalized_record(sample(s),s,2,"b"*64,"2026-11-13T10:17:00+00:00")
    assert row["source_event_date"]=="2026-11-16"
    assert row["source_stock_dividend_per_thousand_raw"]=="180.00000000"
    assert row["source_stock_distribution_ratio_raw"]==""
    assert row["source_ex_rights_reference_price_raw"]=="35.40"
    assert row["source_subscription_quantity_or_ratio_raw"]=="0"
    assert row["source_reference_vs_actual_economic_cashflow_verified"] is False


def test_tpex_preview_real_distinct_odd_field_date_2027():
    s=original.SOURCES[2]
    row=m.normalized_record(sample(s),s,4,"c"*64,"2026-11-13T10:17:00+00:00")
    assert row["source_event_date"]=="2027-01-05"
    assert row["source_security_code"]=="00999C"
    assert row["source_cash_dividend_raw"]=="0.05400000"
    assert row["original_historic_decision_public_known_at_verified"] is False


def test_no_fake_exdate_from_report_day_or_future_known_at():
    s=original.SOURCES[2]
    item=sample(s)
    item["ExRrightsExDividendDate"]="0"
    with pytest.raises(ValueError,match="without guessing"):
        m.normalized_record(item,s,0,"a"*64,"2026-11-13T10:17:00+00:00")


def test_exact_cash_decimal_preserves_zero_vs_null_no_guess():
    assert m.decimal_source_string("1,200.0000")=="1200.0000"
    assert m.decimal_source_string("0.00000")=="0.00000"
    assert m.decimal_source_string("-")==""
    assert m.decimal_source_string("")==""
    for v in ("NaN","Infinity","unreported"):
        with pytest.raises(ValueError):
            m.decimal_source_string(v)


def test_source_date_minmax_precheck_per_dataset():
    assert m.EXPECTED_MIN_MAX["89748"]==("2026-11-13","2026-12-30")
    assert m.EXPECTED_MIN_MAX["11633"]==("2026-11-16","2026-11-16")
    assert m.EXPECTED_MIN_MAX["11634"]==("2026-11-04","2027-01-05")


def test_original_verified_SOURCE_ZIP_must_not_be_fabricated():
    with pytest.raises(ValueError,match="ZIP SHA"):
        m.pin_original_archive(b"demo not real original source")


def test_source_code_name_and_kind_missing_fails_closed():
    s=original.SOURCES[0]
    item=sample(s)
    item["Code"]=""
    with pytest.raises(ValueError,match="absent"):
        m.normalized_record(item,s,3,"b"*64,"2026-11-13T10:17:00+00:00")
    del item["Code"]
    with pytest.raises(ValueError,match="missing original"):
        m.normalized_record(item,s,3,"b"*64,"2026-11-13T10:17:00+00:00")


def test_csv_exact_frozen_source_fields_and_full_row_json():
    items=[m.normalized_record(sample(s),s,i,"a"*64,
                               "2026-11-13T10:17:00+00:00")
           for i,s in enumerate(original.SOURCES)]
    csvdata=m.csv_bytes(items)
    got=list(csv.DictReader(io.StringIO(csvdata.decode())))
    assert len(got)==3
    assert set(got[0])==set(m.COLUMNS)
    assert json.loads(got[0]["source_original_row_json"])["Code"]=="006208"
    assert all(x["original_entitlement_record_and_payment_verified"]=="False"
               for x in got)


def test_ordinary_stock_unknown_even_if_four_digit_code():
    s=original.SOURCES[1]
    row=m.normalized_record(sample(s),s,1,"a"*64,"2026-11-13T10:17:00+00:00")
    assert row["source_security_code"]=="3321"
    assert row["original_stable_PIT_issuer_ordinary_share_verified"] is False
    assert row["original_historic_decision_public_known_at_verified"] is False


def test_corrupt_added_derived_event_column_is_rejected():
    s=original.SOURCES[0]
    row=m.normalized_record(sample(s),s,1,"a"*64,"2026-11-13T10:17:00+00:00")
    row["unverified_v1_2_trade_net_R"]=12
    with pytest.raises(ValueError,match="Undocumented"):
        m.csv_bytes([row])


def test_real_tpex_pending_cash_source_value_is_unknown_not_numeric_zero():
    s=original.SOURCES[2]
    item=sample(s)
    item["CashDividend"]="尚未公告"
    got=m.normalized_record(item,s,15,"a"*64,"2026-11-13T10:17:00+00:00")
    assert got["source_cash_dividend_raw"]==""
    assert got["source_cash_dividend_source_state"]=="PENDING_SOURCE_ANNOUNCEMENT"
    assert json.loads(got["source_original_row_json"])["CashDividend"]=="尚未公告"
    assert got["original_entitlement_record_and_payment_verified"] is False


def test_cash_dividend_zero_and_missing_are_three_distinct_source_states():
    assert m.cash_source_state("0.00000000")=="SOURCE_NUMERIC_REPORTED"
    assert m.cash_source_state("")=="SOURCE_MISSING_NOT_ZERO"
    assert m.cash_source_state("-")=="SOURCE_MISSING_NOT_ZERO"
    assert m.cash_source_state("尚未公告")=="PENDING_SOURCE_ANNOUNCEMENT"
    assert m.decimal_source_string("尚未公告")==""
    assert m.decimal_source_string("0.00000000")=="0.00000000"


def test_frozen_real_tpex_preview_has_41_unannounced_cash_values():
    assert m.EXPECTED_PENDING_CASH=={"89748":0,"11633":0,"11634":41}
    assert m.PENDING_CASH_SENTINELS==frozenset(("尚未公告",))


def test_unknown_unpublished_cash_source_word_still_fails_closed():
    with pytest.raises(ValueError):
        m.cash_source_state("預計下季再公告")
