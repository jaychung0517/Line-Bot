"""Offline proof that daily bulk discovery is bounded and quality-gated."""
import json

from research_backtest.bulk_daily_discovery import SAMPLES, summarize, url_for, run
from research_backtest.bulk_daily_gate import evaluate


def payload_for(market, target):
    if market == "twse":
        fields = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額",
                  "開盤價", "最高價", "最低價", "收盤價"]
        values = [target, "合成樣本", "1,000", "50", "100,000",
                  "100", "102", "99", "101"]
        tables = [{"fields": ["指數", "值"], "data": [["加權指數", "20000"]]},
                  {"fields": fields, "data": [values]}]
    else:
        fields = ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低",
                  "成交股數", "成交金額(元)"]
        values = [target, "合成樣本", "101", "+1", "100", "102",
                  "99", "1,000", "100,000"]
        tables = [{"title": "上櫃股票行情", "fields": fields, "data": [values]},
                  {"title": "管理股票", "fields": fields, "data": []}]
    return json.dumps({"stat": "OK", "tables": tables}, ensure_ascii=False).encode()


def test_dated_market_endpoints_and_small_fixed_sample():
    assert len(SAMPLES) == 6
    assert "MI_INDEX" in url_for("twse", "2016-01-04")
    assert "ALLBUT0999" in url_for("twse", "2025-01-02")
    assert "dailyQuotes" in url_for("tpex", "2016-01-04")
    assert "2016%2F01%2F04" in url_for("tpex", "2016-01-04")


def test_select_by_table_header_not_fixed_table_index():
    twse = summarize(payload_for("twse", "2330"), "twse", "2330")
    tpex = summarize(payload_for("tpex", "6488"), "tpex", "6488")
    assert twse["state"] == "observed" and twse["price_table"]["table_index"] == 1
    assert twse["price_table"]["four_digit_codes"] == 1
    assert tpex["state"] == "observed" and tpex["price_table"]["target_present"]
    assert tpex["price_table"]["table_title"] == "上櫃股票行情"
    assert tpex["separate_regulatory_categories"] == [{"title": "管理股票", "rows": 0, "four_digit_codes": 0}]
    assert tpex["security_type_confirmed"] is False


def test_schema_ambiguity_never_silent():
    raw = json.loads(payload_for("twse", "2330").decode())
    raw["tables"].append(raw["tables"][1])
    summary = summarize(json.dumps(raw).encode(), "twse", "2330")
    assert summary["state"] == "schema_unconfirmed"
    assert summary["candidate_tables"] == 2


def test_complete_sample_never_authorizes_full_market(tmp_path):
    folder = tmp_path / "data"
    samples = (("twse", "2025-01-02", "2330"),
               ("tpex", "2025-01-02", "6488"))
    urls = []
    def downloader(url):
        urls.append(url)
        market = "twse" if "twse.com.tw" in url else "tpex"
        return payload_for(market, "2330" if market == "twse" else "6488"), 1
    report = run(folder, downloader=downloader, sleep=lambda _: None, samples=samples)
    assert len(urls) == 2 and len(report["sources"]) == 2
    assert all(r["state"] == "observed" for r in report["sources"])
    result = evaluate(report, folder, samples=samples)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert not result["errors"] and not result["next_stage_started"]


def test_missing_or_tampered_raw_stops(tmp_path):
    folder = tmp_path / "data"
    samples = (("twse", "2025-01-02", "2330"),)
    report = run(folder,
                 downloader=lambda _url: (payload_for("twse", "2330"), 1),
                 sleep=lambda _: None, samples=samples)
    path = folder / report["sources"][0]["file"]
    path.write_text("altered")
    assert evaluate(report, folder, samples=samples)["status"] == "STOP_ERROR"


def test_bad_schema_and_failed_request_stops(tmp_path):
    folder = tmp_path / "data"
    samples = (("twse", "2025-01-02", "2330"),)
    report = run(folder, downloader=lambda _url: (b'{"stat":"OK","tables":[]}', 1),
                 sleep=lambda _: None, samples=samples)
    assert evaluate(report, folder, samples=samples)["status"] == "STOP_ERROR"



def test_tpex_two_price_tables_are_distinguished_and_no_ordinary_stock_claim():
    raw = json.loads(payload_for("tpex", "6488").decode())
    raw["tables"][1]["data"] = [["9999", "管理股票", "101", "+1", "100",
                                   "102", "99", "1,000", "100,000"]]
    result = summarize(json.dumps(raw, ensure_ascii=False).encode(), "tpex", "6488")
    assert result["state"] == "observed"
    assert result["candidate_tables"] == 2
    assert result["price_table"]["rows"] == 1
    assert result["separate_regulatory_categories"][0]["rows"] == 1
    assert result["security_type_confirmed"] is False


def test_tpex_unknown_third_price_table_fails_closed():
    raw = json.loads(payload_for("tpex", "6488").decode())
    raw["tables"].append({"title": "未知分類", "fields": raw["tables"][0]["fields"],
                          "data": raw["tables"][0]["data"]})
    result = summarize(json.dumps(raw, ensure_ascii=False).encode(), "tpex", "6488")
    assert result["state"] == "schema_unconfirmed"
    assert "未知分類" in result["candidate_titles"]


def test_twse_bulk_endpoint_allowlisted_but_not_unrelated_twse_paths():
    from research_backtest.official_market_probe import download_json
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, limit): return b'{"stat":"OK","tables":[]}'
    called = []
    def opener(req, timeout):
        called.append((req.full_url, timeout))
        return Response()

    official = url_for("twse", "2025-01-02")
    raw, attempts = download_json(official, opener=opener)
    assert attempts == 1 and len(called) == 1
    assert b'"tables"' in raw
    import pytest
    for bad in ("https://www.twse.com.tw/private/something",
                "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"):
        with pytest.raises(ValueError):
            download_json(bad, opener=opener)
    assert len(called) == 1
