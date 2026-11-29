"""Replay frozen private sources for the 2016–2026 snapshot; no HTTP or strategy code."""
import base64
import calendar
import csv
import hashlib
import io
import json
import math
import re
import zipfile
from datetime import date
from pathlib import Path

START, CUTOFF, LAST = "2016-01-01", "2026-11-15", "2026-11-13"
CALSRC = "raw/01_trading_dates.json"
PRICE = "https://openapi.twse.com.tw/v1/indicesReport/MI_5MINS_HIST"
SESSIONS = "https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK"
OHLCKEYS = ("OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex")
REGULAR = tuple(f"{s//3600:02}:{s//60%60:02}:{s%60:02}" for s in range(9*3600+5, 48601, 5))
WINDOWS = {
    "2016": ("2016-01-01", "2016-12-31"), "2017-19": ("2017-01-01", "2019-12-31"),
    "2020-22": ("2020-01-01", "2022-12-31"), "2023-26": ("2023-01-01", LAST),
}
CONFIG = Path(__file__).with_name("sources.json")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_zip(raw):
    """Drive ZIPs and equivalent Actions ZIPs may have different wrapping bytes."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        require(len(set(names)) == len(names), "Duplicate ZIP entries")
        require(sum(i.file_size for i in z.infolist()) <= 550_000_000, "ZIP too large")
        members = {n: z.read(n) for n in names if not n.endswith("/")}
    if "_backup_integrity.json" in members:
        manifest = json.loads(members.pop("_backup_integrity.json"))["files"]
        actual = {n: (len(b), digest(b)) for n, b in members.items()}
        declared = {r["path"]: (r["bytes"], r["sha256"]) for r in manifest}
        require(len(declared) == len(manifest) and actual == declared, "Drive member SHA mismatch")
    return members


def payload_hash(members):
    return digest(canonical({name: digest(raw) for name, raw in members.items()}))


def calendar_days(raw, expected_hash):
    obj = json.loads(raw)
    require(obj.get("status") == 200 and isinstance(obj["data"], list), "Invalid TradingDate response")
    days = [date.fromisoformat(r["date"]).isoformat() for r in obj["data"]]
    require(len(set(days)) == len(days), "Duplicate TradingDate")
    window = sorted(d for d in days if START <= d <= CUTOFF)
    require(window and window[-1] == LAST and digest(canonical(window)) == expected_hash,
            "Historical trading dates changed; keep both versions for review")
    return window


def amount(v):
    require(not isinstance(v, bool), "Boolean price")
    x = float(str(v).replace(",", ""))
    require(math.isfinite(x), "Invalid numeric value")
    return x


def market_bar(raw, day, ref):
    require(digest(raw) == ref["original_raw_sha256"] and ref["source_day"] == day, "Market raw SHA/date mismatch")
    obj = json.loads(raw)
    require(obj.get("status") == 200, "Invalid index response")
    ticks = {}
    for row in obj["data"]:
        stamp = row["date"]
        require(stamp.startswith(day+" ") and stamp[11:] not in ticks, "Wrong or duplicate index timestamp")
        v = row["TAIEX"]
        require(type(v) in (int, float) and math.isfinite(v) and v > 0, "Invalid TAIEX price")
        ticks[stamp[11:]] = v
    require(len(ticks) == ref["row_count"] and ticks.get("13:30:00") == ref["official_133000_close_candidate"],
            "Index close/count differs from cumulative state")
    # The 09:00:00 dissemination can still hold the previous close. Use the first post-open
    # publication for the provisional opening level and require every 5-second interval.
    ohlc = None
    if all(t in ticks for t in REGULAR):
        values = [ticks[t] for t in REGULAR]
        ohlc = [values[0], max(values), min(values), values[-1]]
    return {"ohlc": ohlc, "close": ticks["13:30:00"], "raw_sha256": digest(raw), "rows": len(ticks),
            "origin_run": str(ref["source_archive_run_id"])}


def stock_record(raw, code, ref, period, sessions):
    require(len(raw) == ref["raw_response_bytes"] and digest(raw) == ref["raw_response_sha256"],
            "Stock member differs from checkpoint")
    obj = json.loads(raw)
    require(obj.get("status") == 200 and isinstance(obj.get("data"), list), "Missing stock response")
    seen, invalid, off_calendar = set(), 0, []
    first, last = WINDOWS[period]
    for row in obj["data"]:
        d = row["date"]
        require(row["stock_id"] == code and first <= d <= last and d not in seen, "Wrong code/date or duplicate")
        seen.add(d)
        if d not in sessions:
            off_calendar.append(d)
        o, h, l, c, vol, money = (row[k] for k in ("open","max","min","close","Trading_Volume","Trading_money"))
        vs = (o,h,l,c,vol,money)
        if any(type(v) not in (int,float) for v in vs):
            o,h,l,c,vol,money = map(amount, vs)
        require(all(math.isfinite(v) and v >= 0 for v in (o,h,l,c,vol,money)) and int(vol) == vol,
                "Nonfinite or negative stock data")
        invalid += min(o,l,c,h,vol,money) == 0 or h < max(o,l,c) or l > min(o,h,c)
    obs = ref["source_observed"]
    require(len(seen) == obs["source_rows"] and invalid == obs["unpriced_or_inconsistent_bars"]
            and len(seen)-invalid == obs["priced_valid_source_bars"], "Stock count differs from cumulative state")
    return {"rows": len(seen), "unpriced": invalid, "review": ref["state"] == "SOURCE_REVIEW_REQUIRED",
            "off_calendar": sorted(off_calendar), "raw_sha256": ref["raw_response_sha256"]}


def replay_batch(state, item, members, refs, sessions):
    run, period = str(item["run"]), item["period"]
    expected = refs[period]
    market = item["kind"] == "market"
    manifest = json.loads(members["manifest.json" if market else "batch_manifest.json"])
    records = manifest["entries" if market else "observed"]
    key = "source_archive_run_id" if market else "archive_run_id"
    expected_keys = {k for k,r in expected.items() if str(r[key]) == run}
    paths = {p for p in members if p.startswith("raw/")}
    require(paths == {f"raw/{k}.json" for k in expected_keys} and len(records) == len(paths), "Batch/state members disagree")
    writes = {}
    for r in records:
        path = r["path"] if market else f"raw/{r['code']}.json"
        key_id = Path(path).stem
        require(path in paths and key_id not in writes, "Duplicate/unexpected manifest member")
        b = members[path]
        require(digest(b) == r["sha256" if market else "raw_response_sha256"], "Batch manifest SHA mismatch")
        if market:
            require(key_id in sessions and r["status"] == "ACCEPTED_1330_CANDIDATE", "Unexpected candidate date/status")
            writes[key_id] = market_bar(b, key_id, expected[key_id])
        else:
            writes[key_id] = stock_record(b, key_id, expected[key_id], period, sessions)
    dest = state["market"] if market else state["stocks"].setdefault(period, {})
    require(not dest.keys() & writes.keys(), "Overlapping batches")
    dest.update(writes)


def source_date(v):
    s = str(v).strip()
    if re.fullmatch(r"\d{7}", s):
        return date(int(s[:3])+1911, int(s[3:5]), int(s[5:])).isoformat()
    if "/" in s:
        y, m, d = map(int, s.split("/"))
        return date(y+1911 if y<1911 else y, m, d).isoformat()
    return date.fromisoformat(s).isoformat()


def official_rows(raw, kind):
    """Accept OpenAPI JSON or exchange CSV/JSON monthly exports with named columns."""
    try:
        body = raw.decode("utf-8-sig")
    except UnicodeError:
        body = raw.decode("cp950")
    names = (["日期","開盤指數","最高指數","最低指數","收盤指數"] if kind == "price" else
             ["日期","成交股數","成交金額","成交筆數","發行量加權股價指數"])
    keys = ["Date", *(OHLCKEYS if kind == "price" else ("TradeVolume","TradeValue","Transaction","TAIEX"))]
    if body.lstrip().startswith(("[","{")):
        rows = json.loads(body)
        if isinstance(rows, dict):
            require(rows.get("stat") == "OK", "Unsuccessful TWSE export")
            rows = [dict(zip(rows["fields"], x, strict=True)) for x in rows["data"]]
    else:
        lines = list(csv.reader(io.StringIO(body)))
        start = next(i for i, r in enumerate(lines) if set(names) <= {x.strip() for x in r})
        head = [x.strip() for x in lines[start]]
        rows = [dict(zip(head,r)) for r in lines[start+1:] if r and r[0].strip() and re.match(r'^\d',r[0].strip())]
    require(isinstance(rows, list) and rows, "No official observations")
    result = {}
    for row in rows:
        cols = keys if set(keys) <= row.keys() else names
        d = source_date(row[cols[0]])
        a,b,c,e = (amount(row[k]) for k in cols[1:])
        require(d not in result and min(a,b,c,e)>0, "Duplicate or nonpositive official observation")
        if kind == "price":
            require(b >= max(a,c,e) and c <= min(a,b,e), "Invalid official OHLC")
        result[d] = [a,b,c,e] if kind == "price" else e
    return result


def record_official(state, kind, raw, source, through, month=None):
    rows = official_rows(raw, kind)
    months = {d[:7] for d in rows}
    require(len(months) == 1 and (month is None or month in months), "Wrong or mixed official source month")
    mon = next(iter(months))
    bound = date.fromisoformat(through)
    month_end = date(int(mon[:4]),int(mon[5:]),calendar.monthrange(int(mon[:4]),int(mon[5:]))[1])
    # The latest monthly report is useful only up to the last covered day.
    require(through >= max(rows), "Source coverage ends before a published row")
    eligible = {d:v for d,v in rows.items() if START <= d <= LAST}
    for d,v in eligible.items():
        prev = state["official"][kind].get(d)
        require(prev is None or prev == v, "Conflicting official records")
    key = digest(raw)
    state["official"][kind].update(eligible)
    state["official_sources"][kind+":"+key] = {
        "kind": kind, "sha256": key, "source": source, "month": mon,
        "through": min(bound,month_end).isoformat(), "raw": base64.b64encode(raw).decode(),
    }


def quality(state, sessions):
    days = set(sessions)
    market = state["market"]
    p, s = (state["official"][x] for x in ("price","sessions"))
    anchors = set(p) & set(s) & days & market.keys()
    close_errors = sorted(d for d in anchors if abs(market[d]["close"]-p[d][3]) > .0200001
                          or abs(p[d][3]-s[d]) > .0200001)
    bar_errors = sorted(d for d in anchors if market[d]["ohlc"] and
                        any(abs(a-b) > .0200001 for a,b in zip(market[d]["ohlc"],p[d])))
    incomplete_bars = sorted(d for d,r in market.items() if r["ohlc"] is None)
    off = sorted((set(p)|set(s)|set(market)) - days)
    missing = sorted(days - market.keys())
    official_gaps = sorted(days - anchors)
    def coverage(kind):
        full = set()
        for v in state["official_sources"].values():
            if v["kind"] != kind:
                continue
            year, month = map(int, v["month"].split("-"))
            last = date(year, month, calendar.monthrange(year,month)[1]).isoformat()
            if v["through"] >= min(CUTOFF, last):
                full.add(v["month"])
        return full
    months = {d[:7] for d in sessions}
    missing_months = sorted(months - (coverage("price") & coverage("sessions")))
    stats = {}
    for w in WINDOWS:
        rr = state["stocks"].get(w,{})
        stats[w] = {"raw_verified":len(rr), "source_review":sum(r["review"] for r in rr.values()),
                    "source_rows":sum(r["rows"] for r in rr.values()), "unpriced_rows":sum(r["unpriced"] for r in rr.values()),
                    "off_calendar_rows":sum(len(r["off_calendar"]) for r in rr.values())}
    market_ok = bool(days) and not any((missing,official_gaps,close_errors,bar_errors,off,missing_months))
    return {"period":[START,CUTOFF], "last_session":max(days), "expected_sessions":len(days),
            "market_originals_verified":len(market), "intraday_source_rows":sum(r["rows"] for r in market.values()),
            "candidate_ohlc_days":len(market)-len(incomplete_bars), "candidate_ohlc_incomplete":incomplete_bars,
            "source_ohlc_or_official_available":len({d for d in days if d in p or market.get(d,{}).get("ohlc")}),
            "missing_candidate_dates":missing, "official_price_days":len(p), "official_session_days":len(s),
            "official_joint_days":len(anchors), "official_close_failures":close_errors, "ohlc_disagreements":bar_errors,
            "missing_official_daily_crosscheck":official_gaps, "unverified_official_months":missing_months,
            "off_calendar_market_dates":off, "market_accepted":market_ok, "stock_windows":stats,
            "full_period_gate":"REVIEW_REQUIRED", "stock_identity_and_corporate_actions":"SEPARATE_EVIDENCE_REQUIRED",
            "strategy_or_backtest_started":False, "approval_required_before_strategy":True}
