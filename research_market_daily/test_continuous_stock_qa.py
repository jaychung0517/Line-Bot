import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError

from research_market_daily import continuous_stock_qa as qa
from research_market_daily.audit import canonical
from research_market_daily.run import Local


def seed():
    return {"priority":["1234"],"universe":["1234"],"corporate_codes":["1234"],
            "gaps":{},"ordinary_pit_verified":[],"verified_market_days":[],"verified_months":[],
            "seen":{t:[] for t in qa.TRACKS},"baseline":{t:{} for t in qa.TRACKS}}


def test_resume_dedupe_and_second_batch(tmp_path):
    tasks = [("twse_delisting","delist","11543"),("twse_new_listing","list","11542")]
    data = {"delist":[{"Code":"1234","DelistingDate":"110/01/04"}],
            "list":[{"Code":"1234","ListingDate":"","ApprovedListingDate":"1090102","Company":"例","Note":"櫃轉市"}]}
    seen = []
    def fetch(name):
        seen.append(name)
        return canonical(data[name])
    journal = qa.LocalJournal(tmp_path/"journal")
    first = qa.process("pit",seed(),Local(tmp_path),journal,"100-1",1,fetch,tasks,True)
    assert first["new_evidence"] == 1 and first["backlog"] == 1
    second = qa.process("pit",seed(),Local(tmp_path),journal,"101-1",4,fetch,tasks,True)
    assert second["new_evidence"] == 1 and second["new_accepted"] == 0
    state = qa.reopen(Local(tmp_path),"pit")
    assert len(state["known"]) == 2 and state["revision"] == 2
    third = qa.process("pit",seed(),Local(tmp_path),journal,"102-1",4,fetch,tasks,True)
    assert third["new_evidence"] == 0 and seen == ["delist","list"]
    assert len(set(f.name for f in tmp_path.glob("*.zip"))) == 2


def test_two_errors_cross_runs_and_isolate_other_lane(tmp_path,monkeypatch):
    monkeypatch.setattr(qa,"COOLDOWN",0)
    journal = qa.LocalJournal(tmp_path/"journal")
    attempts = []
    def limited(_):
        attempts.append(1)
        raise HTTPError("https://example.com",503,"Unavailable",None,None)
    jobs = [("twse_delisting","official","11543")]
    for run in ("100-1","101-1","102-1"):
        qa.process("pit",seed(),Local(tmp_path),journal,run,4,limited,jobs,True)
    assert len(attempts) == 2
    errors = sorted(journal.read(),key=lambda r:r["count"])
    assert [r["count"] for r in errors] == [1,2] and errors[-1]["stop"]
    assert errors[-1]["previous"][0]["id"] == errors[0]["id"]
    good = qa.process("corporate_actions",seed(),Local(tmp_path),journal,"103-1",4,
                      lambda _:canonical([{"Code":"1234","Date":"1150911","CashDividend":"1","StockDividendRatio":""}]),
                      [("twse_ex_dividend_preview","official","89748")],True)
    assert good["new_evidence"] == 1 and good["new_accepted"] == 0


def test_independent_checkpoint_writes(tmp_path):
    journal = qa.LocalJournal(tmp_path/"journal")
    sources = {"pit":[("twse_delisting","pit","11543")],
               "corporate_actions":[("twse_ex_dividend_preview","corporate_actions","89748")]}
    def run(track):
        return qa.process(track,seed(),Local(tmp_path),journal,"100-1",4,lambda _:b"[]",sources[track],True)
    with ThreadPoolExecutor() as workers:
        result = list(workers.map(run,sources))
    assert all(r["revision"] == 1 for r in result)
    assert len(list(tmp_path.glob("*.zip"))) == 2


def test_market_requires_month_and_exact_prices():
    rows = {"2016-01-04":{"ohlc":[10,12,9,11]},"2016-01-05":{"ohlc":[11,13,10,12]}}
    raw = ('"日期","開盤指數","最高指數","最低指數","收盤指數"\n'
           '"105/01/04","10","12","9","11"\n"105/01/05","11","13","10","11"\n').encode()
    out = qa.market_batch("market-2016-01",raw,seed(),rows,{})
    assert out["2016-01-04"]["status"] == "verified_ohlc"
    assert out["2016-01-05"]["status"] == "ohlc_discrepancy"
    try:
        qa.market_batch("market-2016-02",raw,seed(),rows,{})
    except ValueError:
        pass
    else:
        raise AssertionError("Wrong month accepted")


def test_forbidden_does_not_retry(tmp_path):
    journal = qa.LocalJournal(tmp_path/"journal")
    attempted = []
    def blocked(_):
        attempted.append(True)
        raise HTTPError("https://example.com",403,"Forbidden",None,None)
    for run in ("100-1","101-1"):
        out = qa.process("pit",seed(),Local(tmp_path),journal,run,4,blocked,[("twse_delisting","official","11543")],True)
    assert len(attempted) == 1 and out["stopped_paths"] == ["twse_delisting"]
