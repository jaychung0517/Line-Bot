"""Pure offline tests: no provider HTTP, no strategies."""
import hashlib
import json
import zipfile
from pathlib import Path
import pytest
from research_backtest.p0_year1_finmind_candidate_ledger import build, read_source, sha


def test_observation_keeps_null_and_ambiguous_identity():
    rows = build([
        {"type": "twse", "stock_id": "2330", "stock_name": "測試", "industry_category": "半導體", "date": "None"},
        {"type": "tpex", "stock_id": "8069", "stock_name": "測試二", "industry_category": "電子", "date": "2025-11-13"},
        {"type": "twse", "stock_id": "0050", "stock_name": "ETF", "industry_category": "ETF", "date": None},
        {"type": "emerging", "stock_id": "1234", "stock_name": "未上市", "industry_category": "", "date": None},
    ], "a", [{"stock_id": "3454", "stock_name": "退場", "date": "2026-03-18"}], "b")
    assert len(rows) == 5
    assert all(r[7] == "false" and r[8] == "false" for r in rows)
    assert any(r[4] == "None" and r[5] == "false" for r in rows)
    assert any(r[9] == "NON_ORDINARY_LABEL" for r in rows)
    assert any(r[6] == "RETROSPECTIVE_DELISTING_NOT_PIT" for r in rows)


def test_sha_rejects_modified_zip(tmp_path):
    p = tmp_path / "source.zip"
    p.write_bytes(b"not a ZIP")
    with pytest.raises(ValueError, match="ZIP SHA256"):
        read_source(p, "0" * 64, "TaiwanStockInfo")


def test_member_hash_guard(tmp_path):
    p = tmp_path / "source.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps({"dataset_results": [
            {"dataset": "TaiwanStockInfo", "state": "SOURCE_VALID",
             "file": "raw/data.json", "sha256": "0" * 64}]}))
        z.writestr("raw/data.json", '{"status":200,"data":[]}')
    with pytest.raises(ValueError, match="member SHA256"):
        read_source(p, sha(p.read_bytes()), "TaiwanStockInfo")
