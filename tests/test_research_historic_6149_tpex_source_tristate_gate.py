"""Synthetic regression guards for public-source historical 6149 three-way status.

Never calls TPEx/FinMind. The separate on-main workflow uses exact SHA-pinned
PRIVATE artifacts and independently reconstructs 12 real dated statuses.
"""
import io
import zipfile

import pytest
from research_backtest import historic_6149_tpex_source_tristate_gate as a


FIELDS = [
    "證券代號", "證券名稱", "變更交易", "分盤交易", "屬管理股票",
    "分盤或管理股票撮合循環時間(分鐘)", "停止交易",
]


def source(day="2008-09-10", row=None, field_override=None, date_override=None):
    fields = field_override if field_override is not None else FIELDS
    return a.canon({
        "date": date_override or day.replace("-", ""), "stat": "ok",
        "tables": [{"title": "變更交易、分盤交易、管理股票與停止交易資訊",
                    "fields": fields, "data": [row] if row else []}],
    })


def test_absent_special_status_is_unknown_not_normal():
    got = a.report_status(source("2008-04-25"), "2008-04-25")
    assert got["status"] == a.STATUS_UNKNOWN
    assert got["gate"] == a.REVIEW
    assert got["listed"] is False


def test_real_2008_periodic_restriction_cannot_be_open_fill():
    row = ["6149", "禾鴻", "Ｙ", "Ｙ", "", "030", ""]
    got = a.report_status(source(row=row), "2008-09-10")
    assert got["status"] == a.STATUS_RESTRICTED
    assert got["minutes"] == 30
    assert got["gate"] == a.RESTRICTED_REVIEW
    assert got["listed"] is True


def test_stop_is_definitive_hard_block_on_that_day_only():
    row = ["6149", "禾鴻", "", "", "", "", "Ｙ"]
    got = a.report_status(source("2008-09-15", row), "2008-09-15")
    assert got["status"] == a.STATUS_STOPPED
    assert got["gate"] == a.DENY
    assert a.report_status(source("2008-09-11"), "2008-09-11")["gate"] == a.REVIEW


def test_other_stock_rows_do_not_justify_6149_normal_trade():
    other = ["6130", "亞全", "Ｙ", "Ｙ", "", "030", ""]
    assert a.report_status(source(row=other), "2008-09-10")["status"] == a.STATUS_UNKNOWN


def test_conflicting_flags_schema_and_wrong_date_fail_closed():
    with pytest.raises(ValueError, match="Conflicting"):
        a.report_status(source(row=["6149", "禾鴻", "Ｙ", "Ｙ", "", "030", "Ｙ"]), "2008-09-10")
    with pytest.raises(ValueError, match="date"):
        a.report_status(source(date_override="20080911"), "2008-09-10")
    with pytest.raises(ValueError, match="column"):
        a.report_status(source(field_override=["證券代號"]), "2008-09-10")
    with pytest.raises(ValueError, match="JSON"):
        a.report_status(b"not-json", "2008-09-10")


def test_duplicate_6149_rows_fail_closed():
    b = a.canon({"date": "20080910", "stat": "ok",
                 "tables": [{"fields": FIELDS, "data": [
                     ["6149", "禾鴻", "Ｙ", "Ｙ", "", "030", ""],
                     ["6149", "禾鴻", "Ｙ", "Ｙ", "", "030", ""],
                 ]}]})
    with pytest.raises(ValueError, match="Duplicate"):
        a.report_status(b, "2008-09-10")


def test_source_zip_exact_sha_members_and_crc():
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("source.json", b"abc")
    raw = f.getvalue()
    assert a.pinned_zip(raw, a.sha(raw), {"source.json"}) == {"source.json": b"abc"}
    with pytest.raises(ValueError, match="SHA"):
        a.pinned_zip(raw, "0" * 64, {"source.json"})
    with pytest.raises(ValueError, match="members"):
        a.pinned_zip(raw, a.sha(raw), {"not-found"})


def test_roc_era_normalization_and_exact_frozen_denominator():
    assert a.roc("2008-09-10") == "97/09/10"
    assert a.roc("2008-04-25") == "97/04/25"
    assert len(a.SEPT_DATES) == 6
    assert len(a.T_DATES) == 3
    with pytest.raises(ValueError, match="SHA"):
        a.derived(b"wrong", b"wrong", b"wrong")


def test_dont_promote_unknown_to_pass():
    for status, gate in (
        (a.STATUS_UNKNOWN, a.REVIEW),
        (a.STATUS_RESTRICTED, a.RESTRICTED_REVIEW),
        (a.STATUS_STOPPED, a.DENY),
    ):
        assert status
        assert not gate.startswith("PASS")
