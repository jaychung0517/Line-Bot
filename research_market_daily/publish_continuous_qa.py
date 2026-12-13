"""Publish output metadata to the research branch; continue only a nonempty backlog."""
import base64
import json
import os
import sys
from pathlib import Path

from .continuous_stock_qa import Journal, TRACKS, now

def main():
    folder = Path(sys.argv[1])
    repo, run = os.environ["GITHUB_REPOSITORY"],os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    branch = "research/v13-dated-official-evidence"
    journal = Journal(repo,os.environ["GH_TOKEN"],run)
    api = f"https://api.github.com/repos/{repo}"
    url = api+"/contents/research_market_daily/stock_qa_progress.json"
    current = journal.call(f"{url}?ref={branch}")
    state = json.loads(base64.b64decode(current["content"]))
    prior = state.get("continuous_actions",{})
    planned = json.loads(os.environ.get("PLANNED_TRACKS","[]"))
    if not isinstance(planned,list) or not set(planned) <= set(TRACKS):
        raise ValueError("Unrecognized planned track")
    tracks = {}
    run_delta = {}
    for track in TRACKS:
        p = folder / (track + ".json")
        if not p.exists():
            if track in planned:
                tracks[track] = {"track":track,"status":"MISSING_REPORT"}
            else:
                tracks[track] = {**prior.get("tracks",{}).get(track,{}),"track":track,
                                 "last_status":prior.get("tracks",{}).get(track,{}).get("status"),
                                 "status":"NO_READY_INPUT","new_evidence":0,"new_accepted":0,"backlog":0}
            continue
        report = json.loads(p.read_bytes())
        if (report.get("track"),report.get("run")) != (track,f"{run}-{attempt}"):
            raise ValueError(f"Unexpected report identity for {track}")
        tracks[track] = report
        run_delta[track] = report
    state["continuous_actions"] = {"run_id":run,"attempt":attempt,"updated_at":now(),
                                   "url":f"https://github.com/{repo}/actions/runs/{run}","tracks":tracks}
    # Read-modify-write with the current blob SHA. A competing write fails instead of being overwritten.
    payload = base64.b64encode((json.dumps(state,ensure_ascii=False,indent=2)+"\n").encode()).decode()
    journal.call(url,{"branch":branch,"sha":current["sha"],"message":"記錄 V1.3 Actions 四路驗收結果 "+run,
                      "content":payload},method="PUT")
    output = {k:{"state":v.get("status"),"new_evidence":v.get("new_evidence"),"new_accepted":v.get("new_accepted"),
                 "backlog":v.get("backlog",0)} for k,v in tracks.items()}
    print(json.dumps(output,ensure_ascii=False))
    if any(v.get("backlog",0)>0 and v.get("batches") for v in run_delta.values()):
        journal.call(api+"/actions/workflows/v13_continuous_data_qa.yml/dispatches",{"ref":"main"})

if __name__ == "__main__":
    main()
