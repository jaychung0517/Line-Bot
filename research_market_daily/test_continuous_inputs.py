from research_market_daily import continuous_stock_qa as qa
from research_market_daily.continuous_corporate_import import results
from research_market_daily.continuous_price_review import shape
from research_market_daily.test_continuous_stock_qa import seed
from research_market_daily.run import Local


def test_licensed_csv_with_roc_dates_and_zero_lookups(tmp_path):
    raw = ("暫停交易證券\n編號,證券代號,暫停交易日期,暫停交易時間,恢復交易日期,恢復交易時間\n"
           "1,2330,115年01月02日,09:00:00,115/01/05,09:00:00\n").encode("cp950")
    config = {"gaps":{"2330|2026-01-02|2026-01-05":1},"ordinary_pit_verified":[]}
    out = qa.matches("twse_halt",raw,config)
    assert out["2330|2026-01-02|2026-01-05"]["status"] == "dated_gap_match"


def test_historical_ex_result_does_not_claim_entitlement():
    raw = "資料日期,股票代號,除權息參考價\n115年06月02日,2330,1200\n".encode("cp950")
    result = results(raw,"twse_ex_result","2026",{"2330"})["twse_ex_result|2330|2026-06-02"]
    assert result["status"] == "effective_event_evidence"
    assert result["settlement_verified"] is False


def test_stock_cause_partition():
    bar = dict(open=0,max=0,min=0,close=0,Trading_Volume=0,Trading_money=0)
    assert shape(bar) == "zero_activity_all_zero_prices"
    assert shape({**bar,"Trading_Volume":4}) == "volume_value_disagreement"
    assert shape({**bar,"Trading_Volume":4,"Trading_money":2}) == "positive_activity_zero_price"
    assert shape(dict(open=1,max=2,min=1,close=2,Trading_Volume=1,Trading_money=2)) is None


def test_closed_snapshot_skips_source_without_new_input(tmp_path):
    state = qa.initial("corporate_actions")
    state["sources"]["twse_ex_dividend_preview"] = "2026-11-29T00:00:00Z"
    assert not qa.pending("corporate_actions",seed(),Local(tmp_path),state,[])
