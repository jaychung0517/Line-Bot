"""No network; synthetic prior-candidate observations and legal time gates."""
import csv
import hashlib
import io
import json
from research_backtest.twse_registration_pit_review import (
    replay,run,verify,innovation_buy_rule,CASES,PRIOR_SHA,LIST_SHA,EXIT_SHA)


def data(tmp_path):
    p=tmp_path/"prior"
    p.mkdir()
    rows=[
      {"code":"2432","delisted_name":"倚天資訊","newlisting_name":"倚天酷碁-創",
       "source_delisting_date":"2008-09-01","source_listing_date":"2023-05-31"},
      {"code":"8497","delisted_name":"格威傳媒","newlisting_name":"聯廣",
       "source_delisting_date":"2020-10-30","source_listing_date":"2018-03-23"},
    ]
    s=io.StringIO(newline="")
    writer=csv.DictWriter(s,fieldnames=rows[0].keys(),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    b=s.getvalue().encode()
    (p/"code_overlap_candidates.csv").write_bytes(b)
    (p/"manifest.json").write_text(json.dumps({
      "state":"TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY","matched_code_pairs":2,
      "source_raw_sha256":{"twse_11542":LIST_SHA,"twse_11543":EXIT_SHA},
      "full_market_backtest_enabled":False,
      "code_overlap_candidates.csv_sha256":hashlib.sha256(b).hexdigest(),
      "code_overlap_candidates.csv_bytes":len(b)}))
    (p/"quality_gate.json").write_text(json.dumps({
      "status":"STOP_REVIEW_REQUIRED","errors":[]}))
    return p,dict(source_sha=hashlib.sha256(b).hexdigest(),expected_count=2)


def test_same_legal_registration_not_contiguous_listing(tmp_path):
    p,opts=data(tmp_path)
    m,rows=replay(p,**opts)
    assert m["reviewed_case_count"]==2
    assert m["unresolved_overlap_codes"]==0
    assert m["ex_post_future_name_codes"]==["8497"]
    assert m["separate_episode_codes"]==["2432"]
    assert all(x["price_continuity_allowed"] is False for x in rows)
    assert all(x["pit_name_verified"] is False for x in rows)


def test_board_rule_both_sides_of_2025_01_06():
    f=innovation_buy_rule
    assert f("2024-12-31","TWSE_INNOVATION",False,True)["requirement_met"] is False
    assert f("2024-12-31","TWSE_INNOVATION",True,True)["requirement_met"] is True
    assert f("2025-01-05","TWSE_INNOVATION",False,True)["requirement_met"] is False
    assert f("2025-01-06","TWSE_INNOVATION",False,False)["requirement_met"] is False
    assert f("2025-01-06","TWSE_INNOVATION",False,True)["requirement_met"] is True
    assert f("2025-01-06","UNKNOWN",False,True)["requirement_met"] is None
    assert f("2025-01-06","TWSE_INNOVATION",False,True)["fill_allowed"] is False


def test_independent_replay_does_not_accept_false_pit(tmp_path):
    p,opts=data(tmp_path)
    out=tmp_path/"out"
    m=run(p,out,**opts)
    assert verify(p,out,**opts)["status"]=="STOP_REVIEW_REQUIRED"
    m["full_market_backtest_enabled"]=True
    (out/"manifest.json").write_text(json.dumps(m))
    assert verify(p,out,**opts)["status"]=="STOP_ERROR"


def test_wrong_original_pins_and_derived_tamper_fail(tmp_path):
    p,opts=data(tmp_path)
    assert run(p,tmp_path/"bad",source_sha=PRIOR_SHA,expected_count=2)["state"]=="STOP_ERROR"
    out=tmp_path/"out"
    run(p,out,**opts)
    (out/"two_registration_review_cases.csv").write_text("forged")
    assert verify(p,out,**opts)["status"]=="STOP_ERROR"


def test_source_urls_exact_and_legal_id_not_a_stock_id():
    assert CASES["2432"]["registry"].endswith("/22089345")
    assert CASES["8497"]["registry"].endswith("/11330555")
    assert CASES["8497"]["rename"]>"2020-10-30"
