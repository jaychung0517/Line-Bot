from research_backtest.pit_corporate_action_evidence_gate import evaluate_event


def event(**changes):
    record = {
        "issuer_id": "issuer-001", "market": "TWSE", "event_type": "split",
        "ex_date": "2026-11-16", "published_at": "2026-11-12T06:00:00+08:00",
        "observed_at": "2026-11-12T06:01:00+08:00",
        "source_sha256": "a" * 64, "source_license": "verified_specific_dataset",
        "adjustment_factor": "2",
    }
    record.update(changes)
    return record


DECISION = "2026-11-12T07:00:00+08:00"


def check(record, **kwargs):
    return evaluate_event(record, DECISION, expected_issuer_id="issuer-001",
                          expected_market="TWSE", **kwargs)


def test_complete_synthetic_evidence_is_review_only():
    result = check(event(), complete_event_coverage=True)
    assert result["status"] == "EVIDENCE_ELIGIBLE_FOR_REVIEW"
    assert result["trade_authorized"] is False


def test_missing_completeness_never_means_no_event():
    assert "incomplete_event_coverage" in check(event())["reasons"]


def test_future_publication_and_ingestion_are_not_pit():
    assert "not_known_asof" in check(event(published_at="2026-11-13T00:00:00+08:00",
                                            observed_at="2026-11-13T01:00:00+08:00"),
                                     complete_event_coverage=True)["reasons"]


def test_observed_before_publication_fails():
    assert "observed_before_published" in check(event(observed_at="2026-11-12T05:00:00+08:00"),
                                                 complete_event_coverage=True)["reasons"]


def test_wrong_issuer_market_fails():
    assert "issuer_market_mismatch" in check(event(issuer_id="issuer-002"),
                                              complete_event_coverage=True)["reasons"]


def test_bad_hash_fails():
    assert "invalid_source_sha256" in check(event(source_sha256="abc"),
                                             complete_event_coverage=True)["reasons"]


def test_unknown_license_fails():
    assert "license_not_verified" in check(event(source_license="unknown"),
                                            complete_event_coverage=True)["reasons"]


def test_naive_timestamp_fails():
    assert "invalid_date_or_timestamp" in check(event(published_at="2026-11-12T06:00:00"),
                                                 complete_event_coverage=True)["reasons"]


def test_split_without_factor_fails():
    assert "missing_or_invalid_adjustment_factor" in check(event(adjustment_factor="0"),
                                                             complete_event_coverage=True)["reasons"]


def test_cash_dividend_does_not_require_split_factor():
    result = check(event(event_type="cash_dividend", adjustment_factor=None),
                   complete_event_coverage=True)
    assert result["status"] == "EVIDENCE_ELIGIBLE_FOR_REVIEW"


def test_invalid_calendar_date_fails():
    assert "invalid_date_or_timestamp" in check(event(ex_date="2026-02-30"),
                                                 complete_event_coverage=True)["reasons"]


def test_missing_field_fails_closed():
    assert "missing_source_sha256" in check(event(source_sha256=""),
                                            complete_event_coverage=True)["reasons"]


def test_unknown_event_type_fails():
    assert "unknown_event_type" in check(event(event_type="unknown"),
                                         complete_event_coverage=True)["reasons"]
