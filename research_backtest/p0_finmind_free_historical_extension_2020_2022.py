"""Use already-proven FinMind Free rate-limited collector ONLY for new 2020-2022 history.

Runs a separate window, schema, artifact namespace, checkpoint and private Drive
backup. Never reload 2023-2026 source to "fill idle time". No other provider.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from contextlib import contextmanager

from research_backtest import p0_finmind_free_year1_hourly_collector as base

WINDOW_START="2020-01-01"
WINDOW_END="2022-12-31"
HIST_SCHEMA="P0_FINMIND_FREE_2020_2022_EXTENSION_PRIVATE_V1"


def configure():
    """Use original tested collector with a NONINTERSECTING date window."""
    base.SCHEMA=HIST_SCHEMA
    base.START=WINDOW_START
    base.YEAR1_START=WINDOW_START  # Existing 'year1_valid' is full extension-year window.
    base.END=WINDOW_END


@contextmanager
def historical_window():
    old={key:getattr(base,key) for key in ("SCHEMA","START","YEAR1_START","END")}
    try:
        configure()
        yield
    finally:
        for key,value in old.items():setattr(base,key,value)


def proof_state(path:Path):
    """Reject any accidental reuse of the original 2023-2026 state even if schema changes."""
    r=json.loads((path/"state.json").read_text(encoding="utf-8"))
    if (r.get("schema")!=HIST_SCHEMA or
        r.get("requested_start")!=WINDOW_START or
        r.get("requested_end")!=WINDOW_END):
        raise ValueError("Wrong historic extension state window")
    return r


def check_download_inputs(state_zip:Path|None):
    if state_zip is None:
        return
    import zipfile
    with zipfile.ZipFile(state_zip) as z:
        if z.testzip() is not None or z.namelist()!=["state.json"]:
            raise ValueError("Wrong historic state ZIP container")
        x=json.loads(z.read("state.json"))
    if (x.get("schema")!=HIST_SCHEMA or x.get("requested_start")!=WINDOW_START or
        x.get("requested_end")!=WINDOW_END):
        raise ValueError("Wrong historic window state archive")


def collect(info_zip:Path,other_zip:Path,output:Path,run_id:str,
            previous_state_zip:Path|None=None, token:str|None=None,
            max_calls:int|None=None, downloader=None,
            sleeper=None,clock=None)->dict:
    check_download_inputs(previous_state_zip)
    kwargs={}
    if downloader is not None:kwargs["downloader"]=downloader
    if sleeper is not None:kwargs["sleeper"]=sleeper
    if clock is not None:kwargs["clock"]=clock
    with historical_window():
        result=base.collect(info_zip,other_zip,previous_state_zip,output,run_id,
                            os.getenv("FINMIND_API_TOKEN","") if token is None else token,
                            max_calls=max_calls,**kwargs)
        proof_state(output/"state")
    result.update({
       "window_start":WINDOW_START,
       "window_end":WINDOW_END,
       "historic_extension_only_no_duplicate_2023_2026":True,
       "target_earlier_3to5year_history_for_exploration":True,
       "marketwide_historic_ordinary_pit_verified":False,
       "formal_dynamic_R_research_not_computed":True,
    })
    (output/"qa"/"historical_extension_stage.json").write_text(
        json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
        encoding="utf-8")
    return result


def verify(output:Path):
    with historical_window():
        s=proof_state(output/"state")
        b=base.verify_batch(output/"batch")
        q=base.verify_checkpoint(output/"state")
    if any(x.get("archive_run_id") is None for x in s["completed"].values()):
        raise ValueError("Original historical archive pointers absent")
    if q["completed_source_responses"]!=len(s["completed"]):
        raise ValueError("Historic source ledger mismatch")
    return {"source_sha_verified":True,"batch":b,"state":q,
            "extension_window":[WINDOW_START,WINDOW_END],
            "formal_backtest":False}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--info-zip",type=Path)
    p.add_argument("--other-zip",type=Path)
    p.add_argument("--previous-state-zip",type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--run-id",default="")
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),ensure_ascii=False,sort_keys=True))
    else:
        if not a.info_zip or not a.other_zip or not a.run_id:
            raise ValueError("Verified original roster ZIPs and run ID required")
        result=collect(a.info_zip,a.other_zip,a.out,a.run_id,a.previous_state_zip)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
