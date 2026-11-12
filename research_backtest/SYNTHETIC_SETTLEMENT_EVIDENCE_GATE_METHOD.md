# Synthetic settlement evidence gate — research-only, NOT a backtest

This isolated module follows synthetic position/cash PR #84. It checks whether a **hypothetical** settlement evidence record has explicit issuer identity, positive share/cash, TWD, trade/settlement chronology, independent broker and settlement proof SHA256 field shapes, original issuer PIT and separately verified settlement calendar flags. It never queries a broker, signs in, validates authenticity of a supplied SHA, infers T+2 from weekends/holidays, or treats OHLC as a fill.

Even when every synthetic field is present, result is SYNTHETIC_EVIDENCE_FIELDS_COMPLETE_NOT_AUTHENTICATED, with actual_execution_verified=False. Missing/future/malformed fields stop for review. No trading action, production code, actual company event, financial return, full-market download, original 2,232 signal cohort, or existing workflow is changed. Six external quality gates remain NOT_VERIFIED.

Acceptance: offline pytest for positive *synthetic-only* record and negative settlement timing, missing proof, malformed hash, issuer mismatch, nonpositive quantity/cash, PIT, currency and calendar. Next empirical gate requires original licensed broker/source documents and actual point-in-time exchange calendar/issuer corporate-action proof, separately reviewed; never claim real settlement from this fixture.
