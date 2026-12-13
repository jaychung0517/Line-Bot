"""Drive-first immutable recovery. Original-provider calls are limited to one missing calendar."""
import argparse
import base64
import csv
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from research_backtest.drive_backup import build_archive, upload
from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import get_quota_usage
from .audit import (CONFIG, CALSRC, CUTOFF, LAST, PRICE, SESSIONS, WINDOWS, calendar_days,
                    canonical, checked_zip, digest, official_rows, payload_hash, quality,
                    record_official, replay_batch, require)

PREFIX = "TW-V13-MarketDaily-v2"
BATCH_SIZE = 8
CAL_URL = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockTradingDate"
LIMIT = 550


def read_url(url, token=None, cap=1_000_000):
    headers = {"Accept":"application/json","User-Agent":"V13-private-market-daily-recovery"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers), timeout=45) as response:
        data = response.read(cap+1)
    require(0 < len(data) <= cap, "Bad source response size")
    return data


def utc():
    return datetime.now(timezone.utc).isoformat()


def read_github_archive(item):
    # Optional recovery of equivalent historical source bytes, using the matching name within
    # a proven source run. No permanent checkpoint depends on a GitHub retention window.
    if "run" not in item or item["kind"] != "market":
        return None
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        return None
    api = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + "/actions"
    run = item["run"]
    names = {f"tw-v13-taiex-spot-private-raw-{run}", f"tw-v13-finmind-free-2016-21-index-originals-{run}"}
    objects = json.loads(read_url(f"{api}/runs/{run}/artifacts?per_page=100",token))["artifacts"]
    found = [x for x in objects if x["name"] in names and not x["expired"]]
    if not found:
        return None
    require(len(found)==1, "Ambiguous original artifact")
    # urllib's default redirect handler would propagate our token to signed object storage.
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
            if new:
                new.remove_header("Authorization")
            return new
    request = urllib.request.Request(f"{api}/artifacts/{found[0]['id']}/zip",
                                     headers={"Authorization":"Bearer "+token})
    with urllib.request.build_opener(Redirect()).open(request,timeout=60) as res:
        raw = res.read(80_000_001)
    require(len(raw)<=80_000_000 and payload_hash(checked_zip(raw))==item["payload_sha256"],
            "Historical artifact payload does not match immutable evidence")
    return raw


class Drive:
    def __init__(self):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from research_backtest.v13_drive_backup_preflight import validate_environment
        self.folder = validate_environment(os.environ)
        cred = Credentials(None,refresh_token=os.environ["TW_VOLUME_GDRIVE_REFRESH_TOKEN"],
                           token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["TW_VOLUME_GDRIVE_CLIENT_ID"],
                           client_secret=os.environ["TW_VOLUME_GDRIVE_CLIENT_SECRET"],scopes=["https://www.googleapis.com/auth/drive.file"])
        self.files = build("drive","v3",credentials=cred,cache_discovery=False).files()
        meta = self.files.get(fileId=self.folder,fields="id,mimeType,trashed,capabilities(canAddChildren)").execute()
        require(meta["mimeType"]=="application/vnd.google-apps.folder" and not meta["trashed"]
                and meta["capabilities"]["canAddChildren"], "Recovery folder unavailable")
        self.objects = {}
        token = None
        while True:
            page = self.files.list(q=f"'{self.folder}' in parents and trashed = false",
                                   fields="nextPageToken,files(id,name,sha256Checksum,size,createdTime)",
                                   pageSize=1000,pageToken=token).execute()
            for obj in page["files"]:
                self.objects.setdefault(obj["name"],[]).append(obj)
            token = page.get("nextPageToken")
            if not token:
                break

    def get(self,name):
        found = self.objects.get(name,[])
        if not found:
            return None
        require(len(found)==1 or len({o.get("sha256Checksum",o["id"]) for o in found})==1,
                f"Ambiguous Drive archive: {name}")
        meta = found[0]
        raw = self.files.get_media(fileId=meta["id"]).execute()
        require(len(raw)==int(meta["size"]) and digest(raw)==meta["sha256Checksum"], f"Drive media SHA mismatch: {name}")
        return raw

    def save(self,out,name,run):
        got = upload(out,self.folder,name,run)
        raw = self.files.get_media(fileId=got["file_id"]).execute()
        require(digest(raw)==got["sha256"] and len(raw)==got["bytes"],"Drive uploaded bytes failed SHA256 readback")
        members = checked_zip(raw)
        require(all((out/k).read_bytes()==v for k,v in members.items()) and
                len(members)==len(list(out.iterdir())), "Drive uploaded members differ")
        print(json.dumps({"checkpoint":name,"file_id":got["file_id"],"sha256":got["sha256"],"bytes":got["bytes"]}),flush=True)


class Local:
    def __init__(self,root):
        self.root = root
        self.objects = {f.name:[] for f in root.glob("*.zip")}

    def get(self,name):
        p = self.root/name
        return p.read_bytes() if p.is_file() else None

    def save(self,out,name,run):
        dest = self.root/name
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/name
            build_archive(out,f,run)
            if dest.exists():
                require(dest.read_bytes()==f.read_bytes(),"Local immutable filename collision")
            else:
                dest.write_bytes(f.read_bytes())
        checked_zip(dest.read_bytes())


def archive(store,item):
    raw = store.get(item["name"])
    if raw is not None:
        require(digest(raw)==item["sha256"], "Frozen archive SHA mismatch: "+item["name"])
    else:
        raw = read_github_archive(item)
        if raw is None:
            raise FileNotFoundError(item["name"])
    members = checked_zip(raw)
    require(payload_hash(members)==item["payload_sha256"], "Frozen payload SHA mismatch: "+item["name"])
    return members


def quota(token):
    try:
        q = get_quota_usage(token)
        return {**q,"max_shared":min(LIMIT,q["api_request_limit"]-50),"checked_utc":utc()}
    except (OSError,ValueError,KeyError,RuntimeError):
        return {"available":False,"checked_utc":utc()}


def get_calendar(store,item,cache,live):
    b = store.get(item["name"])
    if b is None and cache and cache.is_file():
        b = cache.read_bytes()
    if b is not None:
        require(digest(b)==item["sha256"], "Frozen calendar ZIP SHA mismatch")
        raw = checked_zip(b)[CALSRC]
        require(digest(raw)==item["member_sha256"], "Frozen calendar member SHA mismatch")
        return raw,0
    require(live,"Calendar seed missing from offline archives")
    token = os.environ.get("FINMIND_API_TOKEN","")
    # One data call, made only for an irrecoverable calendar and after a fresh shared-account read.
    for attempt in range(70):
        q = quota(token)
        if "max_shared" not in q:
            raise RuntimeError("Shared FinMind quota unavailable; no data call")
        if q["user_count"] + 1 <= q["max_shared"]:
            return read_url(CAL_URL,token,2_000_000),1
        if attempt<69:
            time.sleep(60)
    raise RuntimeError("FinMind calendar request deferred by shared quota")


def initial(raw,config,calls):
    days = calendar_days(raw,config["calendar"]["dates_sha256"])
    return {"format":2,"inventory_sha256":digest(canonical(config)),
            "calendar_raw":base64.b64encode(raw).decode(),"calendar_source_sha256":digest(raw),
            "calendar_count":len(days),"finmind_data_calls":calls,"market":{},"stocks":{},
            "official":{"price":{},"sessions":{}},"official_sources":{},"processed":[],
            "official_attempts":{},"imports":[]}


def restore(store,config):
    candidates = [n for n in store.objects if re.fullmatch(PREFIX+r"-\d{8,20}-\d+-\d+\.zip",n)]
    # Checkpoints are cumulative. Prefer progress count, then run and attempt, never an old artifact ID.
    def seq(n):
        run,attempt,count = map(int,n[:-4].rsplit("-",3)[1:])
        return count,run,attempt
    for n in sorted(candidates,key=seq,reverse=True):
        members = checked_zip(store.get(n))
        state = json.loads(members["state.json"])
        if state.get("inventory_sha256") != digest(canonical(config)):
            continue
        require(state["format"]==2 and len(state["processed"])==seq(n)[0] and
                state["processed"]==[b["name"] for b in config["batches"][:seq(n)[0]]],
                "Invalid recovery checkpoint cursor")
        raw = base64.b64decode(state["calendar_raw"],validate=True)
        require(digest(raw)==state["calendar_source_sha256"],"Checkpoint calendar SHA mismatch")
        days=calendar_days(raw,config["calendar"]["dates_sha256"])
        require(json.loads(members["quality.json"])==quality(state,days),"Checkpoint report mismatch")
        for v in state["official_sources"].values():
            require(digest(base64.b64decode(v["raw"]))==v["sha256"],"Official original SHA mismatch")
        return state
    return None


def source_refs(store,config,days):
    result = {}
    roster = None
    for item in config["states"]:
        obj = json.loads(archive(store,item)["state.json"])
        require(obj["schema"]==item["schema"],"Source state schema mismatch")
        w = item["period"]
        if w in WINDOWS:
            names = set(obj["codes"])
            require((obj["requested_start"],obj["requested_end"])==WINDOWS[w] and
                    len(names)==len(obj["codes"]) and names==obj["completed"].keys() and
                    (roster is None or roster==names), "Incomplete stock census")
            roster = names
        else:
            require(not obj["review_required"] and obj["completed"].keys()==
                    {d for d in days if obj["start"]<=d<=obj["end"]}, "Incomplete market checkpoint")
        result[w] = obj["completed"]
    return result


def load_official_inputs(state,store):
    """Versioned, private owner-authorized monthly source packages, independent of old checkpoints."""
    pattern=r"TW-V13-MarketOfficial-(\d{4}-\d{2})(?:-v\d+)?\.zip"
    for name in sorted(store.objects):
        match=re.fullmatch(pattern,name)
        if not match or name in state["imports"]:
            continue
        members=checked_zip(store.get(name))
        m=json.loads(members["manifest.json"])
        require(m["month"]==match[1] and m["permission_reference"].strip() and
                m["publisher"]=="TWSE" and m["index_kind"]=="TAIEX_PRICE","Missing official provenance")
        for kind, family in [("price","MI_5MINS_HIST"),("sessions","FMTQIK")]:
            origin=m[kind]
            require(bool(re.fullmatch(r"https://(?:www\.|openapi\.)twse\.com\.tw/[^?#]*"+family+
                                      r"(?:[?][^#]*)?",origin["url"],re.I)),"Unexpected official resource")
            b=members[origin["member"]]
            require(digest(b)==origin["sha256"],"Official monthly input SHA mismatch")
            record_official(state,kind,b,origin["url"],origin["through"],m["month"])
        state["imports"].append(name)


def latest_official(state,live):
    if not live:
        return
    for kind,url in (("price",PRICE),("sessions",SESSIONS)):
        if any(x["source"]==url and x["through"]>=CUTOFF for x in state["official_sources"].values()):
            continue
        try:
            raw=read_url(url)
            obs=official_rows(raw,kind)
            through=max(obs)
            record_official(state,kind,raw,url,through)
            state["official_attempts"][kind]={"at":utc(),"status":"archived","rows_in_response":len(obs)}
        except (ValueError,KeyError,UnicodeError,StopIteration,OSError) as e:
            state["official_attempts"][kind]={"at":utc(),"status":"source_unavailable","reason":type(e).__name__}


def publish(state,days,store,run,attempt,output,total):
    qa=quality(state,days)
    output.mkdir(parents=True,exist_ok=True)
    (output/"state.json").write_bytes(canonical(state))
    (output/"quality.json").write_bytes(canonical(qa))
    with (output/"daily.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["date","candidate_open","candidate_high","candidate_low","candidate_close","official_open",
                    "official_high","official_low","official_close","independent_market_close","original_sha256"])
        for d in days:
            row=state["market"].get(d,{})
            v=row.get("ohlc") or ["","","",row.get("close","")]
            w.writerow([d,*v,*state["official"]["price"].get(d,[""]*4),state["official"]["sessions"].get(d,""),row.get("raw_sha256","")])
    gaps = qa["missing_official_daily_crosscheck"]
    (output/"market_gaps.csv").write_text("date\n"+"".join(d+"\n" for d in gaps),encoding="utf-8")
    with (output/"stock_source_review.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f); w.writerow(["period","code","rows","unpriced_rows","off_calendar_dates","source_review","sha256"])
        for period,rows in sorted(state["stocks"].items()):
            for code,rec in sorted(rows.items()):
                if rec["review"] or rec["unpriced"] or rec["off_calendar"]:
                    w.writerow([period,code,rec["rows"],rec["unpriced"],"|".join(rec["off_calendar"]),rec["review"],rec["raw_sha256"]])
    name=f"{PREFIX}-{run}-{attempt}-{len(state['processed'])}.zip"
    store.save(output,name,run+"-"+attempt)
    print(json.dumps({"processed":len(state["processed"]),"remaining_archives":total-len(state["processed"]),
                      "verified_market":len(state["market"]),"official_joint":qa["official_joint_days"],
                      "stocks":{k:v["raw_verified"] for k,v in qa["stock_windows"].items()},
                      "data_calls":state["finmind_data_calls"],"quality":qa["full_period_gate"]}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--local-archives",type=Path)
    p.add_argument("--calendar-cache",type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--run",default=os.getenv("GITHUB_RUN_ID"))
    p.add_argument("--attempt",default=os.getenv("GITHUB_RUN_ATTEMPT","1"))
    args=p.parse_args()
    require(bool(re.fullmatch(r"\d{8,20}",args.run or "")) and args.attempt.isdigit(),"Invalid execution identity")
    live=args.local_archives is None
    config=json.loads(CONFIG.read_bytes())
    total=len(config["batches"])
    store=Drive() if live else Local(args.local_archives)
    state=restore(store,config)
    if state is None:
        raw,calls=get_calendar(store,config["calendar"],args.calendar_cache,live)
        state=initial(raw,config,calls)
    days=calendar_days(base64.b64decode(state["calendar_raw"]),config["calendar"]["dates_sha256"])
    load_official_inputs(state,store)
    latest_official(state,live)
    remaining=config["batches"][len(state["processed"]):]
    if not remaining:
        publish(state,days,store,args.run,args.attempt,args.output,total)
        return
    refs=source_refs(store,config,days)
    for start in range(0,len(remaining),BATCH_SIZE):
        for item in remaining[start:start+BATCH_SIZE]:
            replay_batch(state,item,archive(store,item),refs,set(days))
            state["processed"].append(item["name"])
        if live:
            state["last_quota"]=quota(os.environ.get("FINMIND_API_TOKEN",""))
        publish(state,days,store,args.run,args.attempt,args.output,total)
    require(all(set(state["stocks"][k])==refs[k].keys() for k in WINDOWS) and
            set(state["market"])==set(days),"Incomplete final source replay")


if __name__=="__main__":
    main()
