"""A completed research round must carry PDF content, SHA and explicit limits."""
import importlib.util
import json
import pytest
from research_backtest import v13_research_pdf_publisher as p


def payload():
    return {
     "schema":p.REPORT_SCHEMA,
     "title":"V1.3 量價研究報告",
     "run_id":"43590000000",
     "report_date":"2026-11-14",
     "study_status":"EXPLORATORY_ONLY",
     "methods":["T 收盤2x實際量，T+1可成交才進場","EMA20 已知資訊"],
     "findings":["本輪僅探索，正式 R0 尚未核對"],
     "risks":["歷史下市普通股 PIT 和公司行動仍缺"],
     "next_actions":["先對結構性停損與條件時間停損做出場對照"],
     "source_sha256":{"source_week":"a"*64},
    }


def test_report_contract_full_sections_and_source_sha(tmp_path):
    q=tmp_path/"report.json"
    q.write_text(json.dumps(payload(),ensure_ascii=False),encoding="utf-8")
    assert p.load_report(q)["study_status"]=="EXPLORATORY_ONLY"
    assert p.REPORT_SCHEMA.startswith("TW_VOLUME_V13_")


def test_do_not_misrepresent_exploration_as_verified_formal(tmp_path):
    d=payload()
    d["study_status"]="PIT_VERIFIED_FORMAL"
    q=tmp_path/"bad.json"
    q.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
    with pytest.raises(ValueError,match="Formal report"):
        p.load_report(q)


def test_cannot_include_raw_source_or_credentials(tmp_path):
    d=payload()
    d["api_token"]="SECRETS_DO_NOT_PRINT"
    q=tmp_path/"bad.json"
    q.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
    with pytest.raises(ValueError,match="Private source"):
        p.load_report(q)


@pytest.mark.skipif(importlib.util.find_spec("reportlab") is None,reason="ReportLab optional in base CI; installed for report runs")
def test_pdf_is_a_real_pdf_and_content_hash_replayable(tmp_path):
    q=tmp_path/"report.json"
    q.write_text(json.dumps(payload(),ensure_ascii=False),encoding="utf-8")
    out=tmp_path/"V13_report.pdf"
    result=p.make_pdf(q,out)
    assert out.read_bytes().startswith(b"%PDF")
    assert out.stat().st_size>1000
    assert result["sha256"]==p.hashlib.sha256(out.read_bytes()).hexdigest()
    assert result["upload_to_drive_verified"] is False
