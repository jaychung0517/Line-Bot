"""V1.3 research-only historical issuer-sector / venue money QA gate.

This is NOT full historic issuer PIT reconstruction. It encodes two dated,
public official TPEx sector change notices and discovers current-snapshot
mislabel risk ONLY within the notice's own calendar year before effect.
Earlier years and other issuers remain UNKNOWN, not retroactively fixed.

Never replaces owner-private FinMind sources or starts TAIEX market backtests.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
import math

ANNOUNCEMENT_2025 = (
    "https://dsp.tpex.org.tw/web/announcement/announcement_detail.php?"
    "content_file=MTE0MDIwMTA1NDEuaHRtbA%3D%3D&content_number=MTE0MDIwMTA1NDE%3D"
)
ANNOUNCEMENT_2026 = "https://www.tpex.org.tw/storage/eb_data/11505/11502011171.html"
# old -> new sector, with formal effective dates and code IDs retained
CHANGE_2025 = {
    "2724": ("觀光餐旅", "其他"),
    "3521": ("電腦及週邊設備業", "建材營造"),
    "4950": ("其他", "鋼鐵工業"),
    "5314": ("半導體業", "其他"),
    "5348": ("通信網路業", "運動休閒"),
    "5443": ("光電業", "半導體業"),
    "6187": ("其他電子業", "半導體業"),
    "6208": ("電子零組件業", "半導體業"),
    "6240": ("其他", "資訊服務業"),
    "6829": ("電機機械", "半導體業"),
    "8383": ("其他電子業", "半導體業"),
}
CHANGE_2026 = {
    "1595": ("電子零組件業", "半導體業"),
    "2230": ("電機機械", "居家生活"),
    "3067": ("其他電子業", "居家生活"),
    "3131": ("其他電子業", "半導體業"),
    "3313": ("其他", "建材營造"),
    "4905": ("通信網路業", "生技醫療業"),  # official alias 生技醫療
    "4924": ("電腦及週邊設備業", "綠能環保"),
    "5381": ("電子零組件業", "電機機械"),
    "6125": ("光電業", "電機機械"),
    "6163": ("通信網路業", "資訊服務業"),
    "6236": ("其他", "數位雲端"),
    "7718": ("鋼鐵工業", "電機機械"),
    "8932": ("其他", "數位雲端"),
}
CHANGES = {
    "2025-06-02": (CHANGE_2025, ANNOUNCEMENT_2025),
    "2026-06-01": (CHANGE_2026, ANNOUNCEMENT_2026),
}

# Annual official ST O C K value, not all-security turnover.
# units NTD; source sample must be comparable before called coverage.
OFFICIAL_STOCK_TURNOVER = {
    ("TPEX", 2022): (148786.64*1e8, "https://www.tpex.org.tw/epaper/monthly/202607/zh/statistical_1.html"),
    ("TPEX", 2023): (168467.08*1e8, "https://www.tpex.org.tw/epaper/monthly/202607/zh/statistical_1.html"),
    ("TPEX", 2024): (232524.22*1e8, "https://www.tpex.org.tw/epaper/monthly/202607/zh/statistical_1.html"),
    ("TPEX", 2025): (256674.51*1e8, "https://www.tpex.org.tw/epaper/monthly/202607/zh/statistical_1.html"),
    ("TWSE", 2023): (63170249*1e6, "https://www.twse.com.tw/downloads/zh/about/company/Annual/113/ebook/files/basic-html/page21.html"),
    ("TWSE", 2024): (92288976*1e6, "https://www.twse.com.tw/downloads/zh/about/company/Annual/113/ebook/files/basic-html/page21.html"),
}
RECENT_SNAPSHOT_IS_NOT_PIT = True


def sector_snapshot_timegate(code: str, t_day: str, snapshot_sector: str) -> dict:
    """Returns documented contradictions or unknown, NOT historic PIT labels."""
    if not isinstance(code, str) or not code.isdigit() or len(code) != 4:
        raise ValueError("Invalid exact stock code")
    try:
        t = date.fromisoformat(t_day)
    except (ValueError, TypeError) as e:
        raise ValueError("Malformed signal T day") from e
    status = "NO_OFFICIAL_TRANSITION_EVIDENCE_NOT_PIT_CERTIFIED"
    evidence = []
    for effective, (changes, source_url) in CHANGES.items():
        if code not in changes:
            continue
        cutoff = date.fromisoformat(effective)
        old, new = changes[code]
        if t.year == cutoff.year and t < cutoff and snapshot_sector == new:
            status = "KNOWN_PRE_EFFECTIVE_SNAPSHOT_MISCLASSIFICATION"
            evidence.append({"effective_date": effective, "prior_category": old,
                             "new_category": new, "official_source": source_url})
        elif t < cutoff and t.year < cutoff.year:
            # The transition document does not prove this classification
            # persisted all the way back to an arbitrary earlier year.
            status = "EARLIER_HISTORY_NEEDS_ISSUER_CATEGORY_INTERVALS"
        elif t >= cutoff:
            status = "AFTER_ANNOUNCED_EFFECTIVE_DATE_NOT_FULL_PIT_PROVEN"
    return {
        "status": status, "official_mismatch_evidence": evidence,
        "historical_issuer_day_PIT_verified": False,
        "may_promote_sector_strategy": False,
    }


def official_stock_turnover_denominator_gate(venue: str, year: int,
                                            sampled_money_ntd: float) -> dict:
    """Checks scope consistency only; <=100% never proves coverage."""
    if (venue, year) not in OFFICIAL_STOCK_TURNOVER:
        return {"status": "UNKNOWN_OFFICIAL_ANNUAL_STOCK_DENOMINATOR",
                "observed_to_official_pct": None, "official_url": None,
                "official_daily_sector_denominator_verified": False}
    try:
        money = float(sampled_money_ntd)
    except (TypeError, ValueError, OverflowError) as e:
        raise ValueError("Invalid source market turnover") from e
    if not math.isfinite(money) or money < 0:
        raise ValueError("Invalid source market money")
    official, url = OFFICIAL_STOCK_TURNOVER[(venue, year)]
    ratio = money / official
    return {
        "status": ("FAIL_DIFFERENT_SCOPE_OR_MAPPING" if ratio > 1.000000001
                   else "REVIEW_INSUFFICIENT_FOR_COVERAGE_CERTIFICATION"),
        "observed_to_official_pct": round(ratio*100, 6),
        "official_url": url,
        "official_daily_sector_denominator_verified": False,
    }
