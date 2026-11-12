"""Fake-only reproducibility and safety tests of two archival sources."""
import csv,hashlib,io,json
from research_backtest.tpex_ogd11394_applications import run as tpex_run
from research_backtest.tpex_twse_transfer_date_order import (
    compare,run,verify,TPEX_SHA,TWSE_SHA,TWSE_LIST_SHA,TWSE_EXIT_SHA)

TP = ("申請日期,股票代號,公司名稱,股票上櫃買賣日期,備註\n"
      "100/01/01,1234,A,100/06/01,\n"
      "101/01/01,1234,A,101/06/01,再申請\n"
      "102/01/01,2345,B,102/06/01,\n"
      "103/01/01,3456,C,,\n").encode("utf-8")
TW = (["1234","A","2013-01-01","櫃轉市","True","False","False"],
      ["2345","B","","櫃轉市","True","False","False"],
      ["3456","C","2013-01-01","櫃轉市","True","False","False"],
      ["4567","D","2012-01-01","櫃轉市","True","False","False"])
HEAD=("code","company_name","reported_listing_date","source_note",
      "otc_to_twse_marked","transfer_date_verified","issuer_identity_verified")

def setup(tmp_path):
    t,w=tmp_path/"tpex",tmp_path/"twse"
    tpex_run(t,downloader=lambda:(TP,1))
    w.mkdir()
    f=io.StringIO(newline="");cw=csv.writer(f,lineterminator="\n")
    cw.writerow(HEAD);cw.writerows(TW)
    b=f.getvalue().encode("utf-8")
    (w/"otc_transfer_note_candidates.csv").write_bytes(b)
    (w/"manifest.json").write_text(json.dumps({
      "state":"TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY",
      "source_raw_sha256":{"twse_11542":TWSE_LIST_SHA,"twse_11543":TWSE_EXIT_SHA},
      "total_otc_transfer_note_leads":4,"full_market_backtest_enabled":False,
      "otc_transfer_note_candidates.csv_sha256":hashlib.sha256(b).hexdigest(),
      "otc_transfer_note_candidates.csv_bytes":len(b)}))
    (w/"quality_gate.json").write_text(json.dumps({"status":"STOP_REVIEW_REQUIRED","errors":[]}))
    return t,w,dict(tpex_sha=hashlib.sha256(TP).hexdigest(),
                    twse_sha=hashlib.sha256(b).hexdigest(),n_tp=4,n_tw=4)

def test_match_dates_missingness_reapplications_and_no_promotion(tmp_path):
    t,w,k=setup(tmp_path)
    m,rows=compare(t,w,**k)
    assert len(rows)==4 and m["matching_codes"]==3
    assert m["matching_application_events"]==4
    assert m["multi_application_matching_codes"]==1
    assert m["status_counts"]=={
       "DATES_CONSISTENT_TPEX_BEFORE_TWSE":1,
       "NO_APPLICATION_MATCH_UNKNOWN":1,
       "TPEX_START_UNKNOWN":1,"TWSE_START_UNKNOWN":1}
    assert m["verified_transfer_events"]==0
    assert m["full_market_backtest_enabled"] is False

def test_independent_replay_and_fabricated_pit_blocked(tmp_path):
    t,w,k=setup(tmp_path);out=tmp_path/"out"
    m=run(t,w,out,**k)
    assert verify(t,w,out,**k)["status"]=="STOP_REVIEW_REQUIRED"
    m["full_market_backtest_enabled"]=True
    (out/"manifest.json").write_text(json.dumps(m))
    assert verify(t,w,out,**k)["status"]=="STOP_ERROR"

def test_wrong_pinned_original_sources_fail_closed(tmp_path):
    t,w,k=setup(tmp_path)
    m=run(t,w,tmp_path/"out",tpex_sha=TPEX_SHA,twse_sha=TWSE_SHA,n_tp=4,n_tw=4)
    assert m["state"]=="STOP_ERROR" and "SHA256" in m["error"]

def test_raw_and_output_mutations_detected(tmp_path):
    t,w,k=setup(tmp_path);out=tmp_path/"out"
    run(t,w,out,**k)
    (out/"candidate_transfer_date_order.csv").write_text("modified")
    assert verify(t,w,out,**k)["status"]=="STOP_ERROR"
    (t/"original.csv").write_bytes(b"modified")
    assert verify(t,w,out,**k)["status"]=="STOP_ERROR"

def test_conflicting_dates_flagged_not_promoted(tmp_path):
    t,w,k=setup(tmp_path)
    p=w/"otc_transfer_note_candidates.csv"
    b=p.read_bytes().replace(b"2013-01-01",b"2010-01-01",1)
    p.write_bytes(b)
    m=json.loads((w/"manifest.json").read_text())
    m["otc_transfer_note_candidates.csv_sha256"]=hashlib.sha256(b).hexdigest()
    (w/"manifest.json").write_text(json.dumps(m))
    m,_=compare(t,w,tpex_sha=k["tpex_sha"],twse_sha=hashlib.sha256(b).hexdigest(),
                n_tp=4,n_tw=4)
    assert m["status_counts"]["DATE_ORDER_CONFLICT"]==1
    assert m["verified_transfer_events"]==0
