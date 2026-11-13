"""No-network CBC official ORIGINAL observed source 473 monthly source rows."""
import csv
import io
import json

import pytest

from research_backtest import p0_cbc_real_monthly_473_normalize as m


def example(months=("1987M05","1987M06","1987M07")):
    return json.dumps({
        "meta":{
            "sender":"中央銀行",
            "filename":"EG27M01.px",
            "matrix":"EG27",
            "last_updated":"2026-10-28",
        },
        "data":{
            "dataSets":[
                [x,"130","-","242530","-","985607","-","203081","-",
                 "-","-","1814.28","-"] for x in months
            ],
            "structure":{
                "Table1":[{"data":v} for v in m.RAW_NAMES],
                "Table2":[{"data":"原始值"},{"data":"年增率"}],
            },
        },
    },ensure_ascii=False).encode()


def test_real_cbc_meta_data_matrix_schema_is_recognized():
    rows,stats=m.decode_unpinned_fixture(example())
    assert len(rows)==3
    assert rows[0]["period_month"]=="1987-05"
    assert rows[-1]["period_month"]=="1987-07"
    assert stats["source_month_series_consecutive_without_missing_month"] is True
    assert rows[0]["taiex_weighted_price_index_month_raw"]=="1814.28"
    assert rows[0]["listed_company_count_raw"]=="130"
    assert rows[0]["listed_company_count_yoy_pct"]==""
    assert rows[0]["source_original_sha256"]==m.ORIGINAL_CBC_JSON_SHA


def test_exact_source_original_bytes_required_for_actual_extraction():
    with pytest.raises(ValueError,match="SHA"):
        m.decode_source(example())
    with pytest.raises(ValueError,match="ZIP SHA"):
        m.source_from_pinned_zip(b"not-an-official-SHA-pinned-artifact")


def test_12_month_transition_and_gap_admission():
    assert m.successor("1987-12")=="1988-01"
    assert m.successor("1987-05")=="1987-06"
    rows,_=m.decode_unpinned_fixture(example(("1987M12","1988M01","1988M02")))
    assert rows[1]["period_month"]=="1988-01"
    with pytest.raises(ValueError,match="missing calendar month"):
        m.decode_unpinned_fixture(example(("1987M05","1987M07")))
    with pytest.raises(ValueError,match="repeated"):
        m.decode_unpinned_fixture(example(("1987M05","1987M05")))


def test_decreasing_or_nonexistent_month_is_rejected():
    with pytest.raises(ValueError,match="missing calendar month"):
        m.decode_unpinned_fixture(example(("1987M06","1987M05")))
    with pytest.raises(ValueError,match="Unrecognized"):
        m.decode_unpinned_fixture(example(("1987M13",)))


def test_negative_growth_is_legal_and_missing_not_zero():
    o=json.loads(example())
    o["data"]["dataSets"][0][10]="-42.622"
    o["data"]["dataSets"][0][9]="92367"
    rows,_=m.decode_unpinned_fixture(json.dumps(o,ensure_ascii=False).encode())
    assert rows[0]["listed_daily_average_turnover_million_twd_yoy_pct"]=="-42.622"
    assert rows[0]["listed_daily_average_turnover_million_twd_raw"]=="92367"
    assert rows[1]["listed_daily_average_turnover_million_twd_raw"]==""
    assert rows[1]["listed_daily_average_turnover_million_twd_yoy_pct"]==""


def test_source_decimal_precision_while_rejecting_nan_or_negative_raw():
    assert m.source_decimal("1,234.500",allow_negative=False)=="1234.500"
    assert m.source_decimal("-",allow_negative=False)==""
    assert m.source_decimal("-5.64",allow_negative=True)=="-5.64"
    for val in ("-5","nan","Infinity","abc"):
        with pytest.raises(ValueError):
            m.source_decimal(val,allow_negative=False)


def test_actual_six_metrics_order_change_fails_closed():
    o=json.loads(example())
    o["data"]["structure"]["Table1"][0]={"data":"undocumented different metric"}
    with pytest.raises(ValueError,match="dimension order"):
        m.decode_unpinned_fixture(json.dumps(o,ensure_ascii=False).encode())


def test_no_private_issuer_or_individual_k_enter_csv():
    rows,_=m.decode_unpinned_fixture(example())
    data=m.csv_blob(rows)
    records=list(csv.DictReader(io.StringIO(data.decode())))
    assert len(records)==3
    assert records[0]["period_month"]=="1987-05"
    assert "stock_id" not in data.decode()
    assert "daily_bars" not in data.decode()
    rows[0]["secret_private_issuer_code"]="2330"
    with pytest.raises(ValueError,match="Unexpected"):
        m.csv_blob(rows)


def test_original_record_width_drift_stops():
    o=json.loads(example())
    o["data"]["dataSets"][0]=o["data"]["dataSets"][0][:-1]
    with pytest.raises(ValueError,match="six raw/yoy pairs"):
        m.decode_unpinned_fixture(json.dumps(o,ensure_ascii=False).encode())


def test_original_monthly_source_not_equivalent_daily_prices_or_pit():
    assert m.EXPECTED_MONTH_COUNT==473
    assert m.FIRST_MONTH=="1987-05"
    assert m.LAST_MONTH=="2026-09"
    assert len(m.METRIC_NAMES)==6
    assert len(m.OUTPUT_FIELDS)==14
    assert m.ORIGINAL_CBC_JSON_SHA=="918340861909baa2083effbe19691c69ed30f6f27b50a34995efe9f2cf15405f"
    assert m.ORIGINAL_PRIVATE_ZIP_SHA=="b28b823807eabacfa5658ad8999676e49cdbb3ac3162c9465415c345086eed0f"
