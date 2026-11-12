"""Synthetic-only event cluster regression, no provider HTTP."""
import datetime as dt
import json
import pytest
import research_backtest.real_three_stock_cluster_robustness as m


def fixture():
    base=dt.date(2023,1,1)
    bars={s:[{"date":str(base+dt.timedelta(days=i))} for i in range(90)] for s in m.TICKERS}
    rows=[]
    for symbol in m.TICKERS:
        for i in range(64):
            rows.append({
                "group":"ALL_EVENTS","stock_id":symbol,"spike_day":bars[symbol][i]["date"],
                "pair_status":"MATCHED","nonspike_control_day":bars[symbol][i+1]["date"],
                "event_action_qa":"unknown",
                **{"paired_h"+str(h)+"_gross_difference":0.01 for h in m.HORIZONS},
                **{"spike_h"+str(h)+"_gross":0.02 for h in m.HORIZONS},
                **{"control_h"+str(h)+"_gross":0.01 for h in m.HORIZONS}
            })
    return bars,rows


def test_greedy_keeps_earliest_not_outcome_or_match_status():
    bars,rows=fixture()
    index={s:{r["date"]:i for i,r in enumerate(bars[s])} for s in m.TICKERS}
    kept,dist=m.retain_signals_by_stock_day(rows,index,10)
    assert len(kept)==18
    assert ("2317",bars["2317"][0]["date"]) in kept
    assert ("2317",bars["2317"][1]["date"]) not in kept
    assert ("2317",bars["2317"][11]["date"]) in kept
    assert dist[("2317",bars["2317"][1]["date"])]==1
    rows[1]["pair_status"]="NO_MATCHING_CONTROL"
    rows[1]["paired_h3_gross_difference"]=None
    assert m.retain_signals_by_stock_day(rows,index,10)[0]==kept
    assert len(m.retain_signals_by_stock_day(rows,index,5)[0])==33
    assert len(m.retain_signals_by_stock_day(rows,index,20)[0])==12


def test_pattern_counts_unmatched_and_source_inclusion():
    bars,rows=fixture()
    base=[r for r in rows if r["stock_id"]=="2317"][:3]
    for i,r in enumerate(base):
        row=dict(r,group="prior_20d_breakout")
        row["paired_h3_gross_difference"]=[0.04,0.21,-0.01][i]
        if i==2:
            row["pair_status"]="NO_MATCHING_CONTROL"
        rows.append(row)
    result,ledger,counts=m.sensitivity(rows,bars)
    assert counts=={"0":192,"5":33,"10":18,"20":12}
    before=result["0"]["prior_20d_breakout"]
    assert (before["matched"],before["unmatched"])==(2,1)
    assert before["3"]["mean_pair_diff_pp"]==12.5
    after=result["10"]["prior_20d_breakout"]
    assert after["retained_signal_count"]==1
    assert after["excluded_as_cluster_repeat"]==2
    assert after["3"]["observed_matched_pairs"]==1
    assert after["3"]["mean_pair_diff_pp"]==4
    assert after["3"]["loo_min_diff_pp"] is None
    assert len(ledger)==195 and len(m.csv_bytes(ledger).splitlines())==196


def test_leave_one_ticker_year_out_is_not_ci():
    bars,rows=fixture()
    for r in rows:
        r["pair_status"]="NO_MATCHING_CONTROL"
        for h in m.HORIZONS:
            r["paired_h"+str(h)+"_gross_difference"]=None
    for symbol,difference in (("2317",0.04),("2330",-0.02)):
        old=next(r for r in rows if r["stock_id"]==symbol)
        r=dict(old,group="prior_52w_breakout",pair_status="MATCHED")
        for h in m.HORIZONS:
            r["paired_h"+str(h)+"_gross_difference"]=difference
            r["spike_h"+str(h)+"_gross"]=difference
            r["control_h"+str(h)+"_gross"]=0
        rows.append(r)
    report,_,_=m.sensitivity(rows,bars)
    cell=report["10"]["prior_52w_breakout"]["3"]
    assert cell["observed_matched_pairs"]==2
    assert cell["distinct_ticker_year_units"]==2
    assert cell["mean_pair_diff_pp"]==1.0
    assert cell["loo_min_diff_pp"]==-2.0
    assert cell["loo_max_diff_pp"]==4.0


def test_prior_pinned_derived_artifact_not_replaceable(monkeypatch,tmp_path):
    original=tmp_path/"original"; old=tmp_path/"old"
    original.mkdir();old.mkdir()
    manifest={"state":"THREE_REAL_STOCKS_MATCHED_CONTROL_EXPLORATORY_ONLY",
              "sample_event_count":192,
              "source_artifact_run":m.ORIGINAL_SOURCE_RUN,
              "full_market_backtest_enabled":False}
    body=b"fake-original-derived-contents"
    meta=dict(manifest,derived_csv_sha256=m.sha(body),derived_csv_bytes=len(body))
    meta_raw=json.dumps(meta,sort_keys=True).encode()
    (old/"manifest.json").write_bytes(meta_raw)
    (old/"quality_gate.json").write_text(json.dumps({
        "status":"STOP_REVIEW_REQUIRED","errors":[]}))
    (old/"matched_nonspike_red_k_controls.csv").write_bytes(body)
    monkeypatch.setattr(m,"original_match",lambda _: (manifest,[{"group":"ALL_EVENTS"}]*320))
    monkeypatch.setattr(m,"original_csv",lambda _: body)
    with pytest.raises(ValueError,match="original matched source event denominator"):
        m.load_replayed(original,old,expected_csv=m.sha(body),
                        expected_manifest=m.sha(meta_raw))
    (old/"matched_nonspike_red_k_controls.csv").write_bytes(b"tampered")
    with pytest.raises(ValueError,match="SHA256"):
        m.load_replayed(original,old,expected_csv=m.sha(body),
                        expected_manifest=m.sha(meta_raw))


def test_independence_and_pnl_claims_never_approved():
    assert m.GAPS==(0,5,10,20)
    assert len(m.OLD_MANIFEST_SHA)==len(m.OLD_MATCHED_CSV_SHA)==64
    assert "causal_volume_uplift_verified" in m.FLAGS
    assert "investable_portfolio_pnl_verified" in m.FLAGS
    assert "issuer_day_pit_verified" in m.FLAGS
