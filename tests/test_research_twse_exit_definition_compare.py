"""Offline regression for comparing FSC annual counts and TWSE historic events."""
import hashlib
import json
from research_backtest.fsc_ogd103534_twse_annual import run as fsc_run
from research_backtest.twse_delisted_probe import run as twse_run
from research_backtest.twse_exit_definition_compare import rebuild, generate, verify, SHAS

FSC = ("年度,初次上市_家數,終止上市_家數\n114,9,2\n115,10,\n").encode()
TWSE = ("""<html><table><tr><th>終止上市日期</th><th>公司名稱</th><th>上市編號</th></tr>
<tr><td>114年1月2日</td><td>甲</td><td>1234</td></tr>
<tr><td>114年5月2日</td><td>乙</td><td>910123</td></tr>
<tr><td>114年7月1日</td><td>丙</td><td>3456</td></tr>
<tr><td>115年2月2日</td><td>丁</td><td>5678</td></tr>
</table></html>""").encode()


def fixtures(tmp_path):
    a, b = tmp_path / "fsc", tmp_path / "twse"
    fsc_run(a, downloader=lambda: (FSC, 1))
    twse_run(b, downloader=lambda: (TWSE, 1))
    return a, b, (hashlib.sha256(FSC).hexdigest(),
                   hashlib.sha256(TWSE).hexdigest())


def test_expected_difference_and_null_not_zero(tmp_path):
    a, b, sha = fixtures(tmp_path)
    r, years, details = rebuild(a, b, sha)
    assert (r["fsc_known_exits"], r["twse_ex_post_records"]) == (2, 4)
    assert (r["four_digit_records"], r["other_length_records"]) == (3, 1)
    assert r["raw_mismatch_years"] == [2025]
    assert years[0]["four_digit_minus_fsc"] == 0
    assert years[1]["fsc_exit_count"] is None
    assert years[1]["raw_minus_fsc"] is None
    assert all(x["ordinary_share_verified"] == "False" for x in details)


def test_complete_replay_no_historical_claim(tmp_path):
    a, b, sha = fixtures(tmp_path)
    out = tmp_path / "result"
    m = generate(a, b, out, sha)
    assert m["source_run_ids"] == {"FSC": 43139754730, "TWSE": 43011367739}
    v = verify(a, b, out, sha)
    assert v["status"] == "STOP_REVIEW_REQUIRED"
    assert v["errors"] == [] and v["next_stage_started"] is False


def test_pin_wrong_originals_stops(tmp_path):
    a, b, sha = fixtures(tmp_path)
    m = generate(a, b, tmp_path / "result", SHAS)
    assert m["status"] == "STOP_ERROR"
    assert "pinned" in m["reason"]


def test_reject_tampered_original(tmp_path):
    a, b, sha = fixtures(tmp_path)
    out = tmp_path / "result"
    generate(a, b, out, sha)
    (b / "raw_twse_delist.html").write_text("altered")
    assert verify(a, b, out, sha)["status"] == "STOP_ERROR"


def test_reject_tampered_report_and_pit(tmp_path):
    a, b, sha = fixtures(tmp_path)
    out = tmp_path / "result"
    generate(a, b, out, sha)
    p = out / "manifest.json"
    m = json.loads(p.read_text())
    m["full_backtest_enabled"] = True
    p.write_text(json.dumps(m))
    assert verify(a, b, out, sha)["status"] == "STOP_ERROR"
    m["full_backtest_enabled"] = False
    p.write_text(json.dumps(m))
    (out / "yearly.csv").write_text("fake")
    assert verify(a, b, out, sha)["status"] == "STOP_ERROR"
