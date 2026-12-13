"""Deterministic triage of previously sealed stock bars. No quotes are filled or changed."""
import gzip
import io
import json
from collections import Counter

from .audit import CONFIG, WINDOWS, amount, canonical, checked_zip, digest, require
from .run import archive

PRICE_COLUMNS = ("open","max","min","close","Trading_Volume","Trading_money")
TOTAL_FLAGGED = 164892


def shape(row):
    o,h,l,c,v,m = (amount(row[k]) for k in PRICE_COLUMNS)
    zero = min(o,h,l,c) == 0
    malformed = h < max(o,l,c) or l > min(o,h,c)
    if not (min(o,h,l,c,v,m)==0 or malformed):
        return None
    if v==0 and m==0:
        if max(o,h,l,c)==0:
            return "zero_activity_all_zero_prices"
        if not zero and not malformed:
            return "zero_activity_reference_prices"
        return "zero_activity_mixed_or_malformed_prices"
    if v==0 or m==0:
        return "volume_value_disagreement"
    if zero:
        return "positive_activity_zero_price"
    return "positive_activity_ohlc_order_invalid"


def items():
    return [item for item in json.loads(CONFIG.read_bytes())["batches"] if item["kind"]=="stock"]


def review_archive(store, item, frozen):
    members = archive(store,item)
    period = item["period"]
    begin,end = WINDOWS[period]
    references = frozen["stocks"][period]
    days = frozen["market"]
    manifest = json.loads(members["batch_manifest.json"])["observed"]
    names = {f"raw/{record['code']}.json" for record in manifest}
    require(len(names)==len(manifest) and names=={n for n in members if n.startswith("raw/")},
            "Stock archive manifest inventory mismatch")
    counts, rows_seen = Counter(),0
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer,mode="wb",mtime=0) as out:
        for record in manifest:
            code = record["code"]
            data = members[f"raw/{code}.json"]
            sha = digest(data)
            baseline = references[code]
            require(sha==record["raw_response_sha256"]==baseline["raw_sha256"],"Changed stock archive member")
            obj = json.loads(data)
            require(obj.get("status")==200 and isinstance(obj["data"],list),"Invalid stock response")
            dates,flagged = set(),0
            for row in obj["data"]:
                d = row["date"]
                require(row["stock_id"]==code and begin<=d<=end and d not in dates and d in days,
                        "Incorrect stock code, dates or calendar coverage")
                dates.add(d)
                reason = shape(row)
                if reason:
                    flagged += 1
                    counts[reason] += 1
                    out.write(canonical({"code":code,"date":d,"cause":reason,"original_sha256":sha})+b"\n")
            require(len(dates)==baseline["rows"] and flagged==baseline["unpriced"],
                    "Classification totals differ from sealed baseline")
            rows_seen += len(dates)
    return {"archive":item["name"],"original_sha256":item["sha256"],"responses":len(manifest),"rows":rows_seen,
            "new_classified":sum(counts.values()),"reason_counts":dict(counts),
            "calendar_consistency_passed":sum(counts.values()),"financial_truth_accepted":0},buffer.getvalue()
