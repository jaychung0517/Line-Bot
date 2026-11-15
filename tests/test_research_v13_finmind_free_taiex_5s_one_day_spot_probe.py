"""No-network synthetic tests for one FinMind Free five-second TAIEX probe."""
import json
import pytest
from research_backtest import v13_finmind_free_taiex_5s_one_day_spot_probe as m


def original(rows=None,status=200):
    if rows is None:
        rows=[
            {"date":"2026-11-13 09:00:00","TAIEX":43000.00},
            {"date":"2026-11-13 13:29:55","TAIEX":43674.90},
            {"date":"2026-11-13 13:30:00","TAIEX":43675.12},
        ]
    b=json.dumps({"msg":"success","status":status,"data":rows}).encode()
    return b,m.sha(b)


def test_exact_1330_spot_close_matches_taiwan_official_price_index():
    raw,sha=original()
    result=m.parse_original(raw,sha)
    assert result["row_count"]==3
    assert result["last_quote"]==43675.12
    assert result["single_day_source_probe_accepted"]
    assert result["source_class"]=="SPOT_5SECOND_NOT_TOTAL_RETURN"
    assert result["not_full_2022_2026_coverage"]


def test_wrong_last_time_not_claimed_as_official_close():
    raw,s=original(rows=[{"date":"2026-11-13 13:29:55","TAIEX":43675.12}])
    result=m.parse_original(raw,s)
    assert not result["exact_133000_last_quote"]
    assert not result["single_day_source_probe_accepted"]


def test_133000_mismatching_price_fails_validation():
    raw,s=original(rows=[{"date":"2026-11-13 13:30:00","TAIEX":43000}])
    result=m.parse_original(raw,s)
    assert result["exact_133000_last_quote"]
    assert not result["matches_independent_official_spot_close"]
    assert not result["single_day_source_probe_accepted"]


def test_reject_wrong_day_duplicate_timestamp_or_total_return_price_field():
    for rows in (
      [{"date":"2026-11-12 13:30:00","TAIEX":43675.12}],
      [{"date":"2026-11-13 13:30:00","TAIEX":43675.12},
       {"date":"2026-11-13 13:30:00","TAIEX":43675.12}],
      [{"date":"2026-11-13 13:30:00","price":43675.12}],
    ):
        raw,s=original(rows=rows)
        with pytest.raises(ValueError):
            m.parse_original(raw,s)


def test_reject_wrong_raw_sha_empty_and_wrong_status():
    raw,s=original()
    with pytest.raises(ValueError):
        m.parse_original(raw,"0"*64)
    raw,s=original(rows=[])
    with pytest.raises(ValueError):
        m.parse_original(raw,s)
    raw,s=original(status=402)
    with pytest.raises(ValueError):
        m.parse_original(raw,s)


def test_independent_replay_detects_tampering(tmp_path):
    raw,s=original()
    root=tmp_path/"case";root.mkdir()
    (root/"original_FinMindFree_TAIEX_20261113_5s.json").write_bytes(raw)
    (root/"manifest.json").write_text(json.dumps({
        "raw_response_sha256":s,"derived":m.parse_original(raw,s)}))
    assert m.verify(root)["single_day_source_probe_accepted"]
    (root/"original_FinMindFree_TAIEX_20261113_5s.json").write_bytes(raw+b"!")
    with pytest.raises(ValueError):
        m.verify(root)
