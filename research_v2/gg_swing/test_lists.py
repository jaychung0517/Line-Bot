import json

from research_v2.gg_swing import lists as LS


def test_roc_dates():
    assert LS.roc_date("105/01/28") == "2016-01-28"
    assert LS.roc_date("1050128") == "2016-01-28"
    assert LS.roc_date("105年01月28日") == "2016-01-28"
    assert LS.roc_date("2016/01/28") == "2016-01-28"
    assert LS.roc_date("本日無處置資料") is None
    assert LS.roc_period("105/01/28~105/02/18") == ("2016-01-28", "2016-02-18")
    assert LS.roc_period("105/01/28 至 105/02/18") == ("2016-01-28", "2016-02-18")


def test_parse_tpex_and_twse_shapes(tmp_path):
    tpex = {"tables": [{"fields": ["編號", "公布日期", "證券代號", "證券名稱", "累計", "處置起訖時間"],
                        "data": [[1, "105/01/28", "", "", "", ""],
                                 [2, "105/01/27", "3324", "雙鴻", 1, "105/01/28~105/02/18"]]}]}
    twse = {"stat": "OK", "fields": ["編號", "公布日期", "證券代號", "證券名稱", "累計", "處置條件", "處置起迄時間"],
            "data": [["1", "105/03/01", "2330", "台積電", "1", "x", "105/03/02～105/03/15"]]}
    att = {"stat": "OK", "fields": ["編號", "證券代號", "證券名稱", "累計次數", "注意交易資訊", "日期"],
           "data": [["1", "2330", "台積電", "1", "x", "105/03/01"]]}
    (tmp_path / "tpex_disposal_201601.json").write_text(json.dumps(tpex, ensure_ascii=False))
    (tmp_path / "twse_disposal_201603.json").write_text(json.dumps(twse, ensure_ascii=False))
    (tmp_path / "twse_attention_201603.json").write_text(json.dumps(att, ensure_ascii=False))
    dd, aa = LS.parse(tmp_path, tmp_path / "out")
    assert set(dd["code"]) == {"3324", "2330"}
    row = dd[dd["code"] == "2330"].iloc[0]
    assert (row["start"], row["end"]) == ("2016-03-02", "2016-03-15")
    assert aa.to_dict("records") == [{"market": "twse", "code": "2330", "date": "2016-03-01"}]
    per = LS.disposal_days(dd)
    assert LS.in_disposal(per, "3324", "2016-02-18") and not LS.in_disposal(per, "3324", "2016-02-19")
