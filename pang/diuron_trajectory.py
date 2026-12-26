"""Validate existing Galaxy trajectories and extract basic energy diagnostics."""
import csv
import json
import os
import re
import statistics
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from pang.connectivity import SERVERS, get_json

BASE=SERVERS["GU"]
HID="bbd44e69cb8906b5496af3ce7f3c1c84"
RUNS=[
    ("M01",317,319,10),("M02",324,326,10),("M03",331,333,10),
    ("M04",338,340,10),("M05",345,347,10),("M06",352,354,10),
    ("TIP4PEW_R01",364,366,2),("TIP4PEW_R02",397,399,2),("TIP4PEW_R03",404,406,2),
    ("DW_R01",462,464,5),("DW_R02",468,470,5),("DW_R03",474,476,5),
]
LIMIT=512*1024*1024
key=os.environ["GU_API_KEY"]
out=Path("results/diuron_trajectory")
out.mkdir(parents=True,exist_ok=True)

def download(meta,target):
    req=urllib.request.Request(BASE+"/api/datasets/"+meta["id"]+"/display",headers={"x-api-key":key})
    size=0
    with urllib.request.urlopen(req,timeout=90) as r, target.open("wb") as f:
        while True:
            b=r.read(1024*1024)
            if not b: break
            size+=len(b)
            if size>LIMIT: raise ValueError("Dataset exceeds safety size limit")
            f.write(b)
    if size==0: raise ValueError("Empty dataset")
    return size

def run_gmx(args,stdin=None):
    p=subprocess.run(["gmx",*args],input=stdin,text=True,capture_output=True,timeout=180)
    return p.returncode,p.stdout+"\n"+p.stderr

def xvg_data(path):
    values=[]
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith(("#","@")): continue
        parts=line.split()
        if len(parts)>=2: values.append([float(x) for x in parts])
    return values

def summarize(values):
    if not values: return None
    n=len(values)//2
    return {"mean":statistics.fmean(values),"sd":statistics.stdev(values) if len(values)>1 else 0,
            "first_half_mean":statistics.fmean(values[:n]) if n else None,
            "second_half_mean":statistics.fmean(values[n:])}

def main():
    contents=get_json(BASE+"/api/histories/"+HID+"/contents",key)
    by_hid={x["hid"]:x for x in contents if not x.get("deleted") and not x.get("purged")}
    rows=[]
    for label,xhid,ehid,planned in RUNS:
        row={"run":label,"xtc_hid":xhid,"edr_hid":ehid,"planned_ns":planned,"trajectory_status":"UNVERIFIED","energy_status":"UNVERIFIED"}
        with tempfile.TemporaryDirectory() as work:
            try:
                x=by_hid[xhid]
                e=by_hid[ehid]
                if x.get("extension")!="xtc" or e.get("extension")!="edr" or x.get("state")!="ok" or e.get("state")!="ok":
                    raise ValueError("Incorrect or unavailable dataset")
                # Ensure both files are from the same tool execution by matching output name suffix.
                sx=x["name"].split(" on dataset",1)[-1]
                se=e["name"].split(" on dataset",1)[-1]
                if sx!=se: raise ValueError("Output provenance mismatch")
                xfile=Path(work)/"trajectory.xtc"
                row["xtc_bytes"]=download(x,xfile)
                rc,log=run_gmx(["check","-f",str(xfile)])
                (out/(label+"_gmx_check.txt")).write_text(log)
                matches=re.findall(r"(?i)(?:Last|Reading)\s+frame\s+(-?\d+)\s+time\s+([-+\d.eE]+)",log)
                last=re.findall(r"(?i)Last\s+frame\s+(-?\d+)\s+time\s+([-+\d.eE]+)",log)
                if last:
                    row["last_frame_index"]=int(last[-1][0])
                    row["last_time_ps"]=float(last[-1][1])
                if matches:
                    row["first_reported_time_ps"]=float(matches[0][1])
                if "last_time_ps" in row and "first_reported_time_ps" in row:
                    row["duration_ns"]=(row["last_time_ps"]-row["first_reported_time_ps"])/1000
                row["gmx_check_exit_code"]=rc
                row["trajectory_status"]="PASS" if rc==0 and abs(row.get("duration_ns",-1)-planned)<=0.02 else "REVIEW"
                xfile.unlink()
                efile=Path(work)/"energy.edr"
                row["edr_bytes"]=download(e,efile)
                xvg=out/(label+"_energy.xvg")
                rc,elog=run_gmx(["energy","-f",str(efile),"-o",str(xvg)],"Potential\nTemperature\n0\n")
                (out/(label+"_energy_log.txt")).write_text(elog)
                row["energy_exit_code"]=rc
                if rc==0 and xvg.exists():
                    dat=xvg_data(xvg)
                    if dat and all(len(d)==3 for d in dat):
                        legends=re.findall(r'(?m)^\s*@\s+s(\d+)\s+legend\s+"([^"]+)"',xvg.read_text())
                        names={int(i):s for i,s in legends}
                        row["energy_frames"]=len(dat)
                        row["energy_first_time_ps"]=dat[0][0]
                        row["energy_last_time_ps"]=dat[-1][0]
                        row["energy_series"]={names.get(j,"series_"+str(j)):summarize([d[j+1] for d in dat]) for j in range(2)}
                        row["energy_status"]="PASS"
                    else: row["energy_status"]="REVIEW"
                else: row["energy_status"]="REVIEW"
            except Exception as exc:
                row["error_type"]=type(exc).__name__
        rows.append(row)
        print(json.dumps(row),flush=True)
    (out/"summary.json").write_text(json.dumps(rows,indent=2)+"\n")
    cols=["run","planned_ns","trajectory_status","duration_ns","last_frame_index","last_time_ps","xtc_bytes","energy_status","energy_frames","energy_last_time_ps","error_type"]
    with (out/"summary.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols,extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print("TRAJECTORY_VALIDATION",sum(x["trajectory_status"]=="PASS" for x in rows),"/",len(rows))
    print("ENERGY_EXTRACTION",sum(x["energy_status"]=="PASS" for x in rows),"/",len(rows))
    return int(any(r["trajectory_status"]!="PASS" or r["energy_status"]!="PASS" for r in rows))

if __name__=="__main__":
    raise SystemExit(main())
