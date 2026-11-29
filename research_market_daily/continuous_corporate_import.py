"""Parse authorized exchange result exports as historical evidence, separate from settlement."""
import csv
import io
import json
import re
from datetime import date
from pathlib import Path

from .audit import checked_zip, digest, require

PORTALS = {
    "twse_ex_result": ("TWSE","https://www.twse.com.tw/zh/announcement/ex-right/twt49u.html"),
    "tpex_ex_result": ("TPEX","https://www.tpex.org.tw/zh-tw/announce/market/ex/cal.html"),
}
CODE = ("股票代號","證券代號","代號")
DAY = ("資料日期","除權息日期","除權除息日期")
REFERENCE = ("除權息參考價","除權息參考價格")


def field(row, keys):
    return next((row[k] for k in keys if k in row),"")


def results(raw, source, year, universe):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp950")
    lines = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
    start = next((i for i,r in enumerate(lines) if
                  all(set(aliases).intersection(r) for aliases in (CODE,DAY,REFERENCE))),None)
    require(start is not None,"Missing exchange ex-rights result headers")
    header = lines[start]
    require(len(set(h for h in header if h))==sum(bool(h) for h in header),"Duplicate ex-rights result headers")
    findings = {}
    for line in lines[start+1:]:
        if not any(line) or line[0].startswith(("註","說明")):
            continue
        row = dict(zip(header,line))
        d = re.fullmatch(r"(\d{2,4})[年/-](\d{1,2})[月/-](\d{1,2})日?",field(row,DAY))
        c = field(row,CODE)
        require(d and re.fullmatch(r"[0-9A-Z]{4,7}",c) and len(line)>=len(header)-1,
                "Unrecognized exchange ex-rights result row")
        y,m,n = map(int,d.groups())
        iso = date(y+1911 if y<1911 else y,m,n).isoformat()
        require(iso.startswith(year+"-"),"Exchange ex-rights export includes dates outside the declared year")
        if c in universe and iso<="2026-11-13":
            key = f"{source}|{c}|{iso}"
            evidence = {"status":"effective_event_evidence","code":c,"date":iso,"reference_price":field(row,REFERENCE),
                        "settlement_verified":False}
            require(key not in findings or findings[key]==evidence,"Conflicting exchange ex-rights rows")
            findings[key] = evidence
    return findings


def read_corporate(store,name,source,year):
    files = checked_zip(store.get(name))
    m = json.loads(files["manifest.json"])
    market,portal = PORTALS[source]
    require((m["source"],m["year"],m["publisher"],m["url"])==(source,year,market,portal)
            and bool(m["permission_reference"].strip()),"Unapproved ex-rights import metadata")
    require(Path(m["member"]).name==m["member"],"Unsafe corporate member name")
    raw = files[m["member"]]
    require(digest(raw)==m["sha256"],"Ex-rights original SHA mismatch")
    return raw,portal


def packages(store, handled):
    pattern = r"TW-V13-Corporate-(twse_ex_result|tpex_ex_result)-(20\d\d)-v\d+\.zip"
    return [(f"{m[1]}-{m[2]}",name,"authorized-exchange-export") for name in sorted(store.objects)
            if (m:=re.fullmatch(pattern,name)) and "2016"<=m[2]<="2026" and name not in handled]
